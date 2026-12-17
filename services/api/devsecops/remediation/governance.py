"""Central approval state transitions and narrowly scoped repository execution."""

import hashlib
from datetime import timedelta
from uuid import uuid4

from sqlalchemy import select

from ..agents.contracts import redact
from ..agents.queue import scope_for
from ..errors import Problem
from ..models import Membership
from ..pipelines.api import effective_policy
from ..pipelines.github_models import GitHubExecution, WorkflowRevision
from ..pipelines.graph import Graph, blocking_reason
from ..pipelines.models import Run, Version
from ..pipelines.service import assert_concurrency, create_run
from ..pipelines.state import canonical_digest, now, set_stage, stages_for, wake
from ..pipelines.state import scope_for as run_scope_for
from ..repositories.connections import sealed_item
from ..repositories.internal import call
from ..repositories.models import Configuration, Connection, Repository
from ..workspaces import MANAGERS, audit
from .contracts import Binding
from .models import Attempt, Decision, FindingReview, Patch, Proposal
from .proposals import event, policy, rows
from .providers import FileChange, RemoteIntent


def fetch(db, model, project, identifier, *, lock=False):
    statement = rows(db, model, project).where(model.id == identifier)
    row = db.scalar(statement.with_for_update() if lock else statement)
    if row is None:
        raise Problem(404, "remediation_record_not_found", "The remediation record does not exist in this project.")
    return row


def state(row):
    if row.state in ("pending", "approved") and row.expires_at <= now():
        return "expired"
    return row.state


def approval_binding(project, proposal, patch, run, fixture, revision):
    return Binding(**scope_for(project), proposal_id=proposal.id, patch_id=patch.id, original_run_id=run.id,
                   configuration_id=run.configuration_id, pipeline_version_id=run.pipeline_version_id,
                   policy_digest=canonical_digest(run.policy), reviewer_policy_revision=revision, fixture=fixture,
                   base_sha=patch.base_sha, checksum=patch.checksum).model_dump(mode="json")


def self_approval_permitted(db, project, approval, rules) -> bool:
    if approval.kind != "apply_patch":
        return False
    if rules.get("allow_self"):
        return True
    # Solo-owner/single-manager workspaces have no second manager to review patch applications.
    other_manager = db.scalar(
        select(Membership.user_id).where(
            Membership.organization_id == project.organization_id,
            Membership.role.in_(MANAGERS),
            Membership.user_id != approval.requested_by,
        ).limit(1)
    )
    return other_manager is None


def votes(db, project, approval, rule):
    query = rows(db, Decision, project).join(Membership, (Membership.user_id == Decision.actor_id)
                                            & (Membership.organization_id == Decision.organization_id)).where(
        Decision.approval_id == approval.id, Decision.action == "approve", Membership.role.in_(MANAGERS),
    )
    if not self_approval_permitted(db, project, approval, rule):
        query = query.where(Decision.actor_id != approval.requested_by)
    return list(db.scalars(query))


def approvals_required(approval, rules):
    return rules["high_risk_reviewers"] if approval.risk == "high" else 1


def decide(db, project, scope, actor, approval, body):
    current = state(approval)
    revision, rules = policy(db, project)
    if approval.binding.get("reviewer_policy_revision") != revision or canonical_digest(approval.binding) != approval.digest:
        raise Problem(409, "approval_binding_changed", "The approval policy or action binding changed. Request a new review.")
    patch = fetch(db, Patch, project, approval.patch_id) if approval.patch_id else None
    proposal = fetch(db, Proposal, project, patch.proposal_id, lock=True) if patch else None
    attempt = db.scalar(rows(db, Attempt, project).where(Attempt.approval_id == approval.id).with_for_update())
    if current not in ({"pending", "approved"} if body.action == "revoke" else {"pending"}):
        raise Problem(409, "approval_not_pending", "This request is no longer eligible for the decision.")
    if attempt and (attempt.validation_run_id or attempt.operation.get("started")):
        raise Problem(409, "action_already_started", "The repository operation has already started.")
    if body.action == "approve" and actor.id == approval.requested_by and not self_approval_permitted(
        db, project, approval, rules,
    ):
        raise Problem(403, "self_approval_denied", "A different authorized reviewer must approve this request.")
    if not body.comment and body.action != "approve":
        raise Problem(422, "review_comment_required", "Add a reason for this decision.")
    if redact(body.comment) != body.comment:
        raise Problem(422, "restricted_review_comment", "Remove credential material from the review comment.")
    existing = db.scalar(rows(db, Decision, project).where(
        Decision.approval_id == approval.id, Decision.actor_id == actor.id, Decision.action == body.action))
    if existing:
        return
    db.add(Decision(**scope_for(project), approval_id=approval.id, actor_id=actor.id,
                    action=body.action, comment=body.comment))
    db.flush()
    if body.action == "approve":
        if len(votes(db, project, approval, rules)) >= approvals_required(approval, rules):
            approval.state = "approved" if patch else "completed"
            if patch:
                proposal.state = "approved"
                db.add(Attempt(**scope_for(project), approval_id=approval.id, state="queued", operation={},
                               capability_id=uuid4(), capability_expires_at=approval.expires_at))
            else:
                days = approval.binding["days"]
                db.add(FindingReview(**scope_for(project), finding_id=approval.finding_id, approval_id=approval.id,
                                     disposition=approval.kind, evidence={"justification": approval.binding["justification"],
                                                                          "reviewer": str(actor.id)},
                                     expires_at=None if approval.kind == "reopen" else now() + timedelta(days=days)))
    else:
        approval.state = {"reject": "rejected", "revise": "revision_requested", "revoke": "revoked"}[body.action]
        if proposal:
            proposal.state = approval.state
        if attempt:
            attempt.state, attempt.finished_at = "cancelled", now()
    event(db, project, f"approval.{body.action}", proposal=proposal.id if proposal else None,
          approval=approval.id, actor=actor.id, state=approval.state)
    audit(db, scope.id, actor, f"remediation.{body.action}", str(approval.id), project_id=project.id)


def apply(db, project, actor, scope, approval):
    if approval.kind != "apply_patch":
        raise Problem(409, "unsupported_execution_action", "The approval does not authorize a repository operation.")
    attempt = db.scalar(rows(db, Attempt, project).where(Attempt.approval_id == approval.id).with_for_update())
    if attempt and attempt.validation_run_id:
        return attempt
    if not attempt or state(approval) != "approved" or attempt.capability_expires_at <= now():
        raise Problem(409, "approval_invalid", "A currently approved and unexpired capability is required.")
    revision, rules = policy(db, project)
    requests = attempt.operation.get("requests", 0)
    if requests >= min(rules["max_attempts"], 3):
        raise Problem(409, "repository_retry_limit", "This operation reached its retry limit. Review the recorded result.")
    patch = fetch(db, Patch, project, approval.patch_id)
    proposal = fetch(db, Proposal, project, patch.proposal_id, lock=True)
    latest = db.scalar(rows(db, Patch, project).where(Patch.proposal_id == proposal.id)
                       .order_by(Patch.number.desc()).limit(1))
    run = fetch(db, Run, project, proposal.original_run_id)
    config = fetch(db, Configuration, project, run.configuration_id)
    version = fetch(db, Version, project, run.pipeline_version_id)
    repository = db.scalar(rows(db, Repository, project))
    chosen, effective = effective_policy(db, project)
    expected = approval_binding(project, proposal, patch, run, run.source["external_repository_id"], revision)
    roles = votes(db, project, approval, rules)
    if (latest.id != patch.id or proposal.state != "approved" or approval.binding != expected
            or canonical_digest(expected) != approval.digest or hashlib.sha256(patch.diff.encode()).hexdigest() != patch.checksum
            or len(roles) < approvals_required(approval, rules) or canonical_digest(effective.model_dump()) != expected["policy_digest"]
            or len(config.snapshot["variable_versions"]) or run.source["environment"] == "production"
            or not repository or repository.provider not in {"fixture", "github"}
            or str(repository.id) != run.source["repository_id"] or repository.commit_sha != patch.base_sha):
        raise Problem(409, "approval_stale", "The patch, repository, configuration, reviewers or current policy no longer qualify.")
    graph = Graph.model_validate(version.graph)
    if reason := blocking_reason(graph, effective):
        raise Problem(409, "validation_policy_blocked", reason)
    assert_concurrency(db, project, effective)
    is_github = repository.provider == "github"
    wf = None
    if is_github:
        if not repository.connection_id:
            raise Problem(409, "github_app_required", "Connect a GitHub App installation for this repository.")
        conn = db.get(Connection, repository.connection_id)
        if not conn or conn.revoked_at or not conn.credential:
            raise Problem(409, "integration_revoked", "The GitHub App connection is unavailable or revoked.")
        wf = db.scalar(select(WorkflowRevision).where(
            WorkflowRevision.organization_id == project.organization_id,
            WorkflowRevision.project_id == project.id,
            WorkflowRevision.pipeline_version_id == version.id,
            WorkflowRevision.branch == run.source["branch"],
        ).order_by(WorkflowRevision.created_at.desc()).limit(1))
        if not wf or wf.sync_result.get("status") == "review":
            raise Problem(409, "github_workflow_review_required",
                          "Synchronize a GitHub workflow for this pipeline before remediation validation.")
        issue_text = str(proposal.issue.get("rule") or proposal.issue.get("stage") or proposal.category)[:250]
        solution_text = str(patch.plan.get("hypothesis") or "Apply approved remediation")[:250]
        ev_ids = patch.plan.get("evidence_ids") or [str(proposal.investigation_id)]
        intent = RemoteIntent(
            organization_id=project.organization_id, project_id=project.id, proposal_id=proposal.id,
            approval_id=approval.id, original_run_id=run.id, repository=repository.full_name,
            target_branch=run.source["branch"], base=patch.base_sha, checksum=patch.checksum,
            expires_at=attempt.capability_expires_at, issue=issue_text, solution=solution_text,
            risk=patch.risk, checks=patch.validation["checks"][:12], evidence_ids=ev_ids[:12],
            files=[FileChange(path=patch.validation["path"], content=patch.validation["modified"])],
        )
    try:
        if is_github:
            operation = call("source", "/v1/github-actions", {
                "operation": "remediation_pr",
                "path": repository.full_name,
                "repository_id": int(repository.external_id),
                "branch": run.source["branch"],
                "commit": patch.base_sha,
                "remediation": intent.model_dump(mode="json"),
                "credential": {"binding": sealed_item("integration", project.organization_id, conn.id),
                               "envelope": conn.credential},
            })
            operation["provider"] = "github"
            operation["remote_request"] = {"state": operation["review"]["state"], **operation["review"]}
        else:
            operation = call("remediation_writer", "/v1/apply", {
                "schema_version": "1", "fixture": expected["fixture"], "base_sha": patch.base_sha, "diff": patch.diff,
                "binding": expected, "binding_digest": approval.digest, "approval_id": str(approval.id),
                "capability_id": str(attempt.capability_id), "expires_at": attempt.capability_expires_at.isoformat(),
            }, identity="REMEDIATION_TOKEN")
    except Problem as error:
        # A transport failure can hide a successful ref transaction. Retry the same capability
        # and deterministic ref. Rejection or revocation remains fail-closed.
        attempt.operation = {"started": bool(attempt.operation.get("started") or error.status >= 500),
                             "reason": error.code, "requests": requests + 1}
        event(db, project, "repository.blocked", proposal=proposal.id, approval=approval.id,
              actor=actor.id, reason=error.code)
        return attempt
    if not is_github and operation.get("commit") != patch.validation["commit"]:
        raise Problem(502, "unexpected_writer_commit", "Repository writer returned an unexpected commit.")
    validation = create_run(db, project, actor, scope, version, config, chosen, effective,
                            f"remediation:{attempt.id}", approval.digest, "remediation",
                            str(repository.connection_id) if is_github else None,
                            remediation_source={"branch": operation["branch"], "commit_sha": operation["commit"],
                                                "remediation_base": patch.base_sha,
                                                "remediation_approval": str(approval.id),
                                                "remediation_proposal": str(proposal.id)},
                            schedule_local=not is_github)
    if is_github:
        gh_exec = GitHubExecution(**run_scope_for(validation), workflow_id=wf.id, next_poll_at=now(), jobs={}, evidence={})
        db.add(gh_exec)
        for key, stage_row in stages_for(db, validation).items():
            if key in wf.unavailable:
                set_stage(db, validation, stage_row, "skipped", wf.unavailable[key])
    attempt.operation = {**operation, "started": True, "requests": requests + 1}
    attempt.validation_run_id, attempt.state = validation.id, "validating"
    approval.state, proposal.state = "completed", "validating"
    event(db, project, "repository.committed", proposal=proposal.id, approval=approval.id,
          actor=actor.id, branch=operation["branch"], commit=operation["commit"])
    event(db, project, "validation.queued", proposal=proposal.id, approval=approval.id,
          actor=actor.id, run_id=str(validation.id))
    wake()
    return attempt
