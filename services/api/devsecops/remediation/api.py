"""Authenticated remediation workspace and centralized approval API."""

from datetime import timedelta
from types import SimpleNamespace
from uuid import UUID

from fastapi import APIRouter, BackgroundTasks
from fastapi.responses import Response
from sqlalchemy import func, or_, select

from ..agents.api import get_job
from ..agents.contracts import redact
from ..agents.queue import actor_scope, scope_for
from ..errors import Problem
from ..models import Membership
from ..pipelines.state import canonical_digest, now
from ..repositories.connections import prefix
from ..repositories.project_scope import ScopedProject, lock_project, require_active
from ..scanning.models import Finding, Observation, ScanReport
from ..security import DB, Principal
from ..workspaces import BUILDERS, MANAGERS, Scope, lock_workspace_role, require_role
from .contracts import FindingRequest, Generate, PolicyInput, Review, ReviewerAssignment
from .governance import (
    apply,
    approval_binding,
    approvals_required,
    decide,
    fetch,
    self_approval_permitted,
    state,
)
from .models import (
    Approval,
    Attempt,
    Decision,
    Event,
    FindingReview,
    Patch,
    Policy,
    Proposal,
    finding_disposition,
)
from .proposals import case, event, expires, generate_patch, policy, rows
from .verification import snapshot

workspace = APIRouter(prefix=prefix + "/remediation", tags=["Remediation"])
project = APIRouter(prefix=prefix + "/projects/{project_id}/remediation", tags=["Remediation"])


def fields(row, names: str):
    return {name: getattr(row, name) for name in names.split()}


def proposal_view(row):
    return fields(row, "id project_id investigation_id original_run_id finding_id category state issue generation reason created_at")


def approval_view(row):
    return {**fields(row, "id project_id kind risk digest patch_id finding_id run_id expires_at requested_by created_at"),
            "state": state(row), "agent": "remediation" if row.patch_id else "human"}


def attempt_view(row):
    return fields(row, "id state operation validation_run_id verification created_at finished_at")


@workspace.get("/overview")
def overview(db: DB, scope: Scope):
    counts = dict(db.execute(select(Proposal.state, func.count()).where(Proposal.organization_id == scope.id)
                             .group_by(Proposal.state)).all())
    approvals = dict(db.execute(select(Approval.state, func.count()).where(
        Approval.organization_id == scope.id,
        (Approval.state.not_in(("pending", "approved")) | (Approval.expires_at > now())),
    ).group_by(Approval.state)).all())
    average = db.scalar(select(func.avg(func.extract("epoch", Attempt.finished_at - Proposal.created_at)))
                        .select_from(Attempt).join(Approval, Approval.id == Attempt.approval_id)
                        .join(Patch, Patch.id == Approval.patch_id).join(Proposal, Proposal.id == Patch.proposal_id)
                        .where(Attempt.organization_id == scope.id, Attempt.finished_at.is_not(None),
                               Attempt.state.in_(("verified", "unresolved", "incomplete"))))
    recent = db.scalars(select(Event).where(Event.organization_id == scope.id).order_by(Event.created_at.desc()).limit(12))
    remaining = db.scalar(select(func.count()).select_from(Finding).where(Finding.organization_id == scope.id,
        finding_disposition(Finding).in_(("open", "reopen"))))
    return {"states": counts, "approvals": approvals, "average_seconds": float(average) if average is not None else None,
            "findings_awaiting": remaining,
            "activity": [fields(row, "id project_id proposal_id approval_id kind payload created_at") for row in recent]}


@workspace.get("/proposals")
def proposals(db: DB, scope: Scope, project_id: UUID | None = None, run_id: UUID | None = None,
              finding_id: UUID | None = None):
    query = select(Proposal).where(Proposal.organization_id == scope.id)
    for column, value in ((Proposal.project_id, project_id), (Proposal.original_run_id, run_id),
                          (Proposal.finding_id, finding_id)):
        if value:
            query = query.where(column == value)
    return {"items": [proposal_view(row) for row in db.scalars(query.order_by(Proposal.created_at.desc()).limit(100))]}


@workspace.get("/approvals")
def approvals(db: DB, scope: Scope, project_id: UUID | None = None, risk: str | None = None,
              kind: str | None = None, agent: str | None = None):
    query = select(Approval).where(Approval.organization_id == scope.id)
    for column, value in ((Approval.project_id, project_id), (Approval.risk, risk), (Approval.kind, kind)):
        if value:
            query = query.where(column == value)
    if agent in {"remediation", "human"}:
        query = query.where(Approval.patch_id.is_not(None) if agent == "remediation" else Approval.patch_id.is_(None))
    return {"items": [approval_view(row) for row in db.scalars(query.order_by(Approval.created_at.desc()).limit(100))]}


@project.get("/proposals/{proposal_id}")
def proposal_detail(proposal_id: UUID, db: DB, target: ScopedProject):
    record = fetch(db, Proposal, target, proposal_id)
    revisions = list(db.scalars(rows(db, Patch, target).where(Patch.proposal_id == record.id).order_by(Patch.number.desc())))
    patch = revisions[0] if revisions else None
    approval = db.scalar(rows(db, Approval, target).where(Approval.patch_id == patch.id)) if patch else None
    attempt = db.scalar(rows(db, Attempt, target).where(Attempt.approval_id == approval.id)) if approval else None
    activity = db.scalars(rows(db, Event, target).where(Event.proposal_id == proposal_id).order_by(Event.created_at))
    return {**proposal_view(record),
            "patch": fields(patch, "id number base_sha checksum diff files plan validation risk model created_at") if patch else None,
            "versions": [fields(row, "id number checksum risk created_at") for row in revisions],
            "approval": approval_view(approval) if approval else None, "attempt": attempt_view(attempt) if attempt else None,
            "events": [fields(row, "id kind payload created_at actor_id") for row in activity]}


@project.post("/proposals/{proposal_id}/sync-pr")
def sync_pr_status(proposal_id: UUID, db: DB, scope: Scope, target: ScopedProject):
    from ..repositories.connections import sealed_item
    from ..repositories.internal import call
    from ..repositories.models import Connection, Repository

    record = fetch(db, Proposal, target, proposal_id)
    patch = db.scalar(rows(db, Patch, target).where(Patch.proposal_id == record.id).order_by(Patch.number.desc()).limit(1))
    approval = db.scalar(rows(db, Approval, target).where(Approval.patch_id == patch.id)) if patch else None
    attempt = db.scalar(rows(db, Attempt, target).where(Attempt.approval_id == approval.id).with_for_update()) if approval else None
    if not attempt or not attempt.operation.get("remote_request") or not attempt.operation["remote_request"].get("number"):
        raise Problem(409, "pr_not_available", "No GitHub pull request is associated with this remediation attempt.")
    repo = db.scalar(rows(db, Repository, target))
    if not repo or repo.provider != "github" or not repo.connection_id:
        raise Problem(409, "github_app_required", "GitHub repository connection is unavailable.")
    conn = db.get(Connection, repo.connection_id)
    if not conn or conn.revoked_at or not conn.credential:
        raise Problem(409, "integration_revoked", "The GitHub App connection is unavailable.")
    status = call("source", "/v1/github-actions", {
        "operation": "remediation_pr_status", "path": repo.full_name, "repository_id": int(repo.external_id),
        "pr_number": int(attempt.operation["remote_request"]["number"]),
        "credential": {"binding": sealed_item("integration", target.organization_id, conn.id),
                       "envelope": conn.credential},
    })
    attempt.operation = {**attempt.operation, "review": status, "remote_request": status}
    return {"proposal_id": record.id, "review": status}


@project.get("/proposals/{proposal_id}/patch")
def download(proposal_id: UUID, db: DB, target: ScopedProject):
    record = fetch(db, Proposal, target, proposal_id)
    patch = db.scalar(rows(db, Patch, target).where(Patch.proposal_id == record.id).order_by(Patch.number.desc()).limit(1))
    if not patch:
        raise Problem(404, "patch_not_available", "There is no validated patch for this proposal.")
    return Response(patch.diff, media_type="text/x-diff",
                    headers={"Content-Disposition": f'attachment; filename="remediation-{patch.id}.patch"'})


@project.get("/proposals/{proposal_id}/comparison")
def comparison(proposal_id: UUID, db: DB, target: ScopedProject):
    from ..pipelines.models import Run

    record = fetch(db, Proposal, target, proposal_id)
    attempts = list(db.scalars(rows(db, Attempt, target).join(Approval, Approval.id == Attempt.approval_id)
                               .join(Patch, Patch.id == Approval.patch_id).where(Patch.proposal_id == record.id)
                               .order_by(Attempt.created_at.desc())))
    attempt = attempts[0] if attempts else None
    before = snapshot(db, fetch(db, Run, target, record.original_run_id))[0]
    return {"before": before, "after": attempt.verification["after"] if attempt and attempt.verification else None,
            "verification": attempt.verification if attempt else None, "attempts": [attempt_view(row) for row in attempts]}


@project.post("/proposals")
async def generate(body: Generate, tasks: BackgroundTasks, db: DB, scope: Scope, actor: Principal,
                   target: ScopedProject):
    from ..pipelines.models import Run

    require_role(scope, BUILDERS)
    require_active(target)
    job = get_job(db, target, body.investigation_id)
    original = fetch(db, Run, target, job.run_id) if job.run_id else None
    finding = fetch(db, Finding, target, job.finding_id) if job.finding_id else None
    category, issue = case(db, target, job, original, finding)
    # Actor context is established per transaction, including after the external inference.
    request_identity = SimpleNamespace(actor_id=actor.id, organization_id=target.organization_id,
                                       project_id=target.id, run_id=job.run_id, finding_id=job.finding_id, input={})
    feedback = ""
    with actor_scope(request_identity) as access:
        transaction, scoped = access.db, access.project
        lock_project(transaction, scoped)
        revision, rules = policy(transaction, scoped)
        record = transaction.scalar(rows(transaction, Proposal, scoped).where(
            or_(
                Proposal.investigation_id == job.id,
                (Proposal.original_run_id == original.id)
                & (Proposal.finding_id == job.finding_id)
                & (Proposal.category == category),
            )
        ).order_by(Proposal.created_at.desc()).limit(1))
        if record:
            if record.state == "generating":
                started = transaction.scalar(select(func.max(Event.created_at)).where(Event.proposal_id == record.id,
                                                                                        Event.kind == "patch.generating"))
                if started and started > now() - timedelta(seconds=145):
                    return proposal_view(record)
            elif record.state not in {"revision_requested", "blocked", "cancelled", "unresolved", "incomplete"}:
                return proposal_view(record)
            previous = transaction.scalar(rows(transaction, Patch, scoped).where(Patch.proposal_id == record.id)
                                          .order_by(Patch.number.desc()).limit(1))
            max_tries = rules["max_attempts"] if previous else max(rules["max_attempts"], 10)
            if record.generation >= max_tries:
                raise Problem(409, "remediation_attempt_limit", "The proposal has reached its generation limit.")
            if previous:
                review = transaction.scalar(rows(transaction, Decision, scoped).join(
                    Approval, Approval.id == Decision.approval_id).where(Approval.patch_id == previous.id,
                    Decision.action == "revise").order_by(Decision.created_at.desc()).limit(1))
                validation = transaction.scalar(rows(transaction, Attempt, scoped).join(
                    Approval, Approval.id == Attempt.approval_id).where(Approval.patch_id == previous.id))
                if review:
                    feedback = review.comment
                elif validation and validation.verification:
                    outcome = validation.verification
                    feedback = (f"Validation execution {validation.validation_run_id} recorded {outcome['state']}. "
                                + ", ".join(outcome["failures"] + outcome["limitations"]))
            elif record.reason:
                feedback = "The previous generation was blocked by " + record.reason + ". Use the recorded source evidence."
            record.category, record.issue = category, issue
            record.state, record.reason, record.generation = "generating", None, record.generation + 1
        else:
            record = Proposal(**scope_for(scoped), investigation_id=job.id, original_run_id=original.id,
                              finding_id=job.finding_id, requested_by=actor.id, category=category,
                              issue=issue, state="generating", generation=1)
            transaction.add(record)
            transaction.flush()
        event(transaction, scoped, "patch.generating", proposal=record.id, actor=actor.id,
              generation=record.generation, base=original.source["commit_sha"])
    tasks.add_task(complete_generation, record, job, original, feedback, request_identity)
    return proposal_view(record)


async def complete_generation(record, job, original, feedback, request_identity):
    generation = record.generation
    try:
        with actor_scope(request_identity) as access:
            fixture, result = await generate_patch(access.db, access.project, job, original, record, feedback)
        failure = None
    except TimeoutError:
        failure = "remediation_generation_timed_out"
    except Problem as error:
        failure = error.code
    except Exception as error:
        failure = f"remediation_error:{type(error).__name__}"
    with actor_scope(request_identity) as access:
        transaction, scoped = access.db, access.project
        lock_project(transaction, scoped)
        current = fetch(transaction, Proposal, scoped, record.id, lock=True)
        if current.state != "generating" or current.generation != generation:
            return proposal_view(current)
        if not failure:
            duplicate = transaction.scalar(rows(transaction, Patch, scoped).where(
                Patch.proposal_id == current.id, Patch.checksum == result["checksum"]))
            if duplicate:
                failure = "duplicate_patch"
        if failure:
            current.state, current.reason = "blocked", failure
            event(transaction, scoped, "patch.blocked", proposal=current.id,
                  actor=request_identity.actor_id, reason=failure)
        else:
            patch = Patch(**scope_for(scoped), proposal_id=current.id, number=generation, **result)
            transaction.add(patch)
            transaction.flush()
            revision, rules = policy(transaction, scoped)
            binding = approval_binding(scoped, current, patch, original, fixture, revision)
            approval = Approval(**scope_for(scoped), patch_id=patch.id, finding_id=current.finding_id, run_id=original.id,
                                requested_by=request_identity.actor_id, kind="apply_patch", risk=patch.risk, state="pending",
                                binding=binding, digest=canonical_digest(binding), expires_at=expires(rules))
            transaction.add(approval)
            transaction.flush()
            current.state = "pending_review"
            event(transaction, scoped, "patch.validated", proposal=current.id, approval=approval.id,
                  actor=request_identity.actor_id,
                  checks=patch.validation["checks"], risk=patch.risk, patch=patch.checksum)
            event(transaction, scoped, "approval.requested", proposal=current.id, approval=approval.id,
                  actor=request_identity.actor_id)
        return proposal_view(current)


@project.post("/proposals/{proposal_id}/cancel")
def cancel(proposal_id: UUID, db: DB, scope: Scope, actor: Principal, target: ScopedProject):
    require_role(lock_workspace_role(db, scope, actor), BUILDERS)
    lock_project(db, target)
    record = fetch(db, Proposal, target, proposal_id, lock=True)
    if record.requested_by != actor.id and scope.role not in MANAGERS:
        raise Problem(403, "cancel_denied", "Only the requester or an administrator can cancel generation.")
    if record.state != "generating":
        raise Problem(409, "proposal_not_generating", "Only an in-progress generation can be canceled here.")
    record.state, record.reason = "cancelled", "cancelled_by_reviewer"
    event(db, target, "patch.cancelled", proposal=record.id, actor=actor.id)
    return proposal_view(record)


@project.get("/approvals/{approval_id}")
def approval_detail(approval_id: UUID, db: DB, target: ScopedProject):
    row = fetch(db, Approval, target, approval_id)
    decisions = db.scalars(rows(db, Decision, target).where(Decision.approval_id == row.id).order_by(Decision.created_at))
    activity = list(db.scalars(rows(db, Event, target).where(
        Event.approval_id == row.id).order_by(Event.created_at, Event.id)))
    assignment = next((item.payload["reviewer_id"] for item in reversed(activity)
                       if item.kind == "approval.reviewer_assigned"), None)
    patch = fetch(db, Patch, target, row.patch_id) if row.patch_id else None
    return {**approval_view(row), "binding": row.binding, "proposal_id": patch.proposal_id if patch else None,
            "required_reviewers": approvals_required(row, policy(db, target)[1]), "assigned_reviewer": assignment,
            "decisions": [fields(item, "id actor_id action comment created_at") for item in decisions],
            "events": [fields(item, "id kind actor_id payload created_at") for item in activity]}


@project.put("/approvals/{approval_id}/reviewer")
def assign_reviewer(approval_id: UUID, body: ReviewerAssignment, db: DB, scope: Scope,
                    actor: Principal, target: ScopedProject):
    require_role(lock_workspace_role(db, scope, actor), MANAGERS)
    lock_project(db, target)
    db.refresh(target)
    require_active(target)
    approval = fetch(db, Approval, target, approval_id, lock=True)
    if state(approval) != "pending":
        raise Problem(409, "approval_not_pending", "Reviewer assignment requires a pending approval.")
    role = db.scalar(select(Membership.role).where(Membership.organization_id == scope.id,
                                                  Membership.user_id == body.reviewer_id))
    if role not in MANAGERS or (body.reviewer_id == approval.requested_by and not self_approval_permitted(
        db, target, approval, policy(db, target)[1],
    )):
        raise Problem(422, "reviewer_ineligible", "Choose an eligible reviewer from this workspace.")
    previous = db.scalar(rows(db, Event, target).where(Event.approval_id == approval.id,
        Event.kind == "approval.reviewer_assigned").order_by(Event.created_at.desc(), Event.id.desc()).limit(1))
    reviewer = str(body.reviewer_id)
    if not previous or previous.payload["reviewer_id"] != reviewer:
        event(db, target, "approval.reviewer_assigned", approval=approval.id, actor=actor.id, reviewer_id=reviewer)
    return {"assigned_reviewer": reviewer}


@project.post("/approvals/{approval_id}/decisions")
def decision(approval_id: UUID, body: Review, db: DB, scope: Scope, actor: Principal, target: ScopedProject):
    current_scope = lock_workspace_role(db, scope, actor)
    require_role(current_scope, MANAGERS)
    lock_project(db, target)
    db.refresh(target)
    require_active(target)
    approval = fetch(db, Approval, target, approval_id, lock=True)
    decide(db, target, current_scope, actor, approval, body)
    return approval_view(approval)


@project.post("/approvals/{approval_id}/apply")
def execute(approval_id: UUID, db: DB, scope: Scope, actor: Principal, target: ScopedProject):
    current_scope = lock_workspace_role(db, scope, actor)
    require_role(current_scope, MANAGERS)
    lock_project(db, target)
    db.refresh(target)
    require_active(target)
    approval = fetch(db, Approval, target, approval_id, lock=True)
    return attempt_view(apply(db, target, actor, current_scope, approval))


@project.get("/policy")
def get_policy(db: DB, target: ScopedProject):
    revision, rules = policy(db, target)
    return {"revision": revision, **rules}


@project.put("/policy")
def save_policy(body: PolicyInput, db: DB, scope: Scope, actor: Principal, target: ScopedProject):
    require_role(lock_workspace_role(db, scope, actor), MANAGERS)
    lock_project(db, target)
    require_active(target)
    revision, _ = policy(db, target)
    if revision != body.revision:
        raise Problem(409, "approval_policy_changed", "Reload the approval policy before saving.")
    rules = body.model_dump(exclude={"revision"})
    db.add(Policy(**scope_for(target), revision=revision + 1, rules=rules))
    event(db, target, "policy.updated", actor=actor.id, revision=revision + 1)
    return {"revision": revision + 1, **rules}


@project.get("/findings/{finding_id}/reviews")
def finding_reviews(finding_id: UUID, db: DB, target: ScopedProject):
    fetch(db, Finding, target, finding_id)
    history = list(db.scalars(rows(db, FindingReview, target).where(FindingReview.finding_id == finding_id)
                              .order_by(FindingReview.created_at.desc()).limit(100)))
    requests = db.scalars(rows(db, Approval, target).where(Approval.finding_id == finding_id, Approval.patch_id.is_(None))
                          .order_by(Approval.created_at.desc()).limit(100))
    current = next((item for item in history if not item.expires_at or item.expires_at > now()), None)
    return {"current": current.disposition if current else "open",
            "items": [fields(row, "id disposition evidence approval_id attempt_id expires_at created_at") for row in history],
            "requests": [approval_view(row) for row in requests]}


@project.post("/findings/{finding_id}/reviews", status_code=201)
def finding_request(finding_id: UUID, body: FindingRequest, db: DB, scope: Scope, actor: Principal, target: ScopedProject):
    require_role(lock_workspace_role(db, scope, actor), BUILDERS)
    lock_project(db, target)
    require_active(target)
    finding = fetch(db, Finding, target, finding_id)
    if redact(body.justification) != body.justification:
        raise Problem(422, "restricted_justification", "Remove credential material from the justification.")
    current = db.scalar(rows(db, Approval, target).where(Approval.finding_id == finding_id, Approval.kind == body.kind,
                                                         Approval.state == "pending", Approval.expires_at > now()))
    if current:
        return approval_view(current)
    revision, rules = policy(db, target)
    report = db.scalar(rows(db, ScanReport, target).join(Observation, Observation.report_id == ScanReport.id)
                       .where(Observation.finding_id == finding_id, ScanReport.status == "completed")
                       .order_by(ScanReport.created_at.desc()).limit(1))
    binding = {"version": "1", "action": body.kind, "project_id": str(target.id),
               "organization_id": str(scope.id), "finding_id": str(finding.id), "fingerprint": finding.fingerprint,
               "reviewer_policy_revision": revision, "justification": body.justification, "days": body.days}
    if report:
        binding.update(report_id=str(report.id), run_id=str(report.run_id), commit=report.commit_sha)
    approval = Approval(**scope_for(target), finding_id=finding.id, requested_by=actor.id,
                        run_id=report.run_id if report else None,
                        kind=body.kind, risk="high" if body.kind in {"risk_acceptance", "temporary_suppression"} else "medium",
                        state="pending", binding=binding, digest=canonical_digest(binding), expires_at=expires(rules))
    db.add(approval)
    db.flush()
    event(db, target, "approval.requested", approval=approval.id, actor=actor.id, finding_id=str(finding_id))
    return approval_view(approval)
