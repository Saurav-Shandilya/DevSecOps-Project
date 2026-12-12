"""Project-scoped deployment targets, approvals and event history."""

import hashlib
import os
import time
from datetime import timedelta
from secrets import token_urlsafe
from typing import Annotated, Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, Query, Request
from fastapi.encoders import jsonable_encoder
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, select, text
from sqlalchemy.exc import IntegrityError

from ..db import context
from ..errors import Problem
from ..models import Membership, Project
from ..pipelines.api import next_session
from ..pipelines.state import canonical_digest, now
from ..releases.models import Release
from ..releases.service import scope_query
from ..repositories.connections import prefix
from ..repositories.models import Configuration, Environment, Repository
from ..repositories.onboarding import env_row
from ..repositories.project_scope import ScopedProject, require_active
from ..security import DB, Principal, digest, principal
from ..workspaces import BUILDERS, MANAGERS, Scope, audit, lock_workspace_role, require_role, workspace_scope
from .contracts import Review, Rollback, Schedule, TargetInput
from .models import ACTIVE, TERMINAL, Approval, Deployment, DeploymentAuthorization, Event, Target
from .oidc import verify_github_oidc
from .state import binding, bound_inputs, lookup, record, redeem, transition

project_routes = APIRouter(prefix=prefix + "/projects/{project_id}", tags=["Deployments"])
workspace_routes = APIRouter(prefix=prefix, tags=["Deployments"])
github_routes = APIRouter(prefix="/deployments/github", tags=["GitHub Deployments"])
Cursor = Annotated[int, Query(ge=0, le=2_147_483_647)]


def target_view(row):
    return {"id": row.id, "project_id": row.project_id, "environment_id": row.environment_id,
            **row.configuration, "created_at": row.created_at}


def view(row, *, target=None, environment=None, release=None, project_name=None):
    return {"id": row.id, "project_id": row.project_id, "project_name": project_name, "target_id": row.target_id,
            "release_id": row.release_id, "target": target, "environment": environment or row.binding["environment"],
            "application_version": release, "configuration_id": row.configuration_id, "state": row.state,
            "reason": row.reason, "rollback_of": row.rollback_of, "requested_by": row.requested_by,
            "created_at": row.created_at, "started_at": row.started_at, "completed_at": row.completed_at,
            "binding_digest": row.binding_digest, "expires_at": row.expires_at}


@workspace_routes.get("/deployments")
def history(db: DB, scope: Scope, project_id: UUID | None = None, environment: str | None = None,
            state: str | None = None):
    filters = [Deployment.organization_id == scope.id]
    if project_id is not None:
        filters.append(Deployment.project_id == project_id)
    if environment:
        filters.append(Deployment.binding["environment"].astext == environment)
    if state:
        filters.append(Deployment.state == state)
    rows = db.execute(select(Deployment, Target.name, Environment.name, Release.application_version, Project.name)
        .join(Target, Deployment.target_id == Target.id).join(Environment, Deployment.environment_id == Environment.id)
        .join(Release, Deployment.release_id == Release.id).join(Project, Deployment.project_id == Project.id)
        .where(*filters).order_by(Deployment.created_at.desc(), Deployment.id).limit(100))
    return {"items": [view(row, target=target, environment=env, release=release, project_name=name)
                      for row, target, env, release, name in rows]}


@workspace_routes.get("/deployment-metrics")
def metrics(db: DB, scope: Scope):
    base = Deployment.organization_id == scope.id
    counts = dict(db.execute(select(Deployment.state, func.count()).where(base).group_by(Deployment.state)).all())
    duration = db.scalar(select(func.avg(func.extract("epoch", Deployment.completed_at - Deployment.started_at)))
                         .where(base, Deployment.state.in_(("healthy", "failed", "rolled_back"))))
    return {"total": sum(counts.values()), "successful": counts.get("healthy", 0), "failed": counts.get("failed", 0),
            "active": sum(counts.get(state, 0) for state in ACTIVE if state != "awaiting_approval"),
            "pending_approvals": counts.get("awaiting_approval", 0), "rollback_count": counts.get("rolled_back", 0),
            "average_duration_seconds": float(duration) if duration is not None else None}


@project_routes.get("/deployment-targets")
def targets(db: DB, project: ScopedProject):
    rows = db.scalars(scope_query(Target, project).order_by(Target.name, Target.id).limit(100))
    return {"items": [target_view(row) for row in rows], "private_execution_enabled": enabled()}


def enabled():
    return os.getenv("DELIVERY_ENABLED") == "1"


@project_routes.post("/deployment-targets", status_code=201)
def create_target(body: TargetInput, db: DB, project: ScopedProject, scope: Scope, actor: Principal):
    scope = lock_workspace_role(db, scope, actor)
    require_role(scope, MANAGERS)
    environment = env_row(db, project, body.environment, lock=True)
    db.refresh(project)
    require_active(project)
    if db.scalar(scope_query(Target, project).where(Target.environment_id == environment.id, Target.name == body.name)):
        raise Problem(409, "target_name_in_use", "A target with this name already exists in the environment.")
    row = Target(organization_id=project.organization_id, project_id=project.id, environment_id=environment.id,
                 name=body.name, provider=body.provider, configuration=body.model_dump(), created_by=actor.id)
    db.add(row)
    db.flush()
    audit(db, scope.id, actor, "deployment.target_created", str(row.id), project_id=project.id)
    return target_view(row)


def schedule(db, project, scope, actor, body, *, rollback_of=None):
    scope = lock_workspace_role(db, scope, actor)
    require_role(scope, MANAGERS if rollback_of else BUILDERS)
    db.refresh(project)
    require_active(project)
    target = lookup(db, Target, project, body.target_id)
    environment = lookup(db, Environment, project, target.environment_id, lock=True)
    release = lookup(db, Release, project, body.release_id)
    config = lookup(db, Configuration, project, body.configuration_id)
    duplicate = db.scalar(scope_query(Deployment, project).where(Deployment.request_id == body.request_id))
    if duplicate:
        if (duplicate.release_id, duplicate.target_id, duplicate.configuration_id, duplicate.rollback_of) != (
            release.id, target.id, config.id, rollback_of,
        ):
            raise Problem(409, "deployment_request_conflict", "This request identifier already binds different inputs.")
        return view(duplicate)
    if config.environment_id != environment.id:
        raise Problem(409, "deployment_configuration_mismatch", "Select a configuration for this environment.")
    pending = db.scalar(scope_query(Deployment, project).where(
        Deployment.environment_id == environment.id, Deployment.state.in_(ACTIVE),
    ).with_for_update())
    if pending:
        if pending.state in {"awaiting_approval", "queued"} and pending.expires_at <= now():
            transition(db, pending, "blocked", "authorization_expired")
            db.flush()
        else:
            raise Problem(409, "environment_deployment_active", "Another delivery is active in this environment.")
    row = Deployment(id=uuid4(), organization_id=project.organization_id, project_id=project.id,
                     environment_id=environment.id, target_id=target.id, release_id=release.id,
                     configuration_id=config.id, rollback_of=rollback_of, request_id=body.request_id,
                     requested_by=actor.id, expires_at=now() + timedelta(hours=2), sequence=0)
    row.binding = binding(row, release, target, config, environment)
    row.binding_digest = canonical_digest(row.binding)
    try:
        *_, settings = bound_inputs(db, project, row)
        repo = db.scalar(scope_query(Repository, project))
        github_managed = bool(repo and repo.provider == "github" and repo.execution_provider == "github-actions")
        if not github_managed and not enabled():
            raise Problem(409, "deployment_worker_unavailable", "Private deployment execution is disabled.")
        transition(db, row, "awaiting_approval" if settings.require_approval or rollback_of or environment.name == "production" else "queued")
    except Problem as error:
        transition(db, row, "blocked", error.code)
    db.add(row)
    db.flush()
    audit(db, scope.id, actor, "deployment.requested", str(row.id), project_id=project.id)
    return view(row)


@project_routes.post("/deployments", status_code=201)
def deploy(body: Schedule, db: DB, project: ScopedProject, scope: Scope, actor: Principal):
    return schedule(db, project, scope, actor, body)


@project_routes.post("/deployments/{deployment_id}/rollback", status_code=201)
def rollback(deployment_id: UUID, body: Rollback, db: DB, project: ScopedProject, scope: Scope, actor: Principal):
    require_role(scope, MANAGERS)
    failed = lookup(db, Deployment, project, deployment_id)
    restore = lookup(db, Deployment, project, body.restore_deployment_id)
    if (failed.state not in {"healthy", "failed", "rolled_back"} or restore.state not in {"healthy", "rolled_back"}
            or failed.target_id != restore.target_id or restore.created_at >= failed.created_at):
        raise Problem(409, "rollback_source_invalid", "Select a previous verified deployment on the same target.")
    return schedule(db, project, scope, actor, Schedule(request_id=body.request_id, target_id=restore.target_id,
                    release_id=restore.release_id, configuration_id=restore.configuration_id), rollback_of=failed.id)


@project_routes.get("/deployments/{deployment_id}")
def inspect(deployment_id: UUID, db: DB, project: ScopedProject):
    row = lookup(db, Deployment, project, deployment_id)
    target = lookup(db, Target, project, row.target_id)
    release = lookup(db, Release, project, row.release_id)
    approval = db.get(Approval, row.id)
    return {**view(row, target=target.name, release=release.application_version, project_name=project.name),
            "binding": row.binding, "target_configuration": target.configuration,
            "approval": {"reviewer_id": approval.reviewer_id, "decision": approval.decision,
                         "created_at": approval.created_at} if approval else None}


@project_routes.post("/deployments/{deployment_id}/review")
def review(deployment_id: UUID, body: Review, db: DB, project: ScopedProject, scope: Scope, actor: Principal):
    scope = lock_workspace_role(db, scope, actor)
    require_role(scope, MANAGERS)
    row = lookup(db, Deployment, project, deployment_id, lock=True)
    if row.requested_by == actor.id:
        raise Problem(403, "self_approval_denied", "A different authorized reviewer must make this decision.")
    if row.state != "awaiting_approval" or body.binding_digest != row.binding_digest:
        raise Problem(409, "approval_stale", "The deployment is no longer awaiting a decision for this binding.")
    bound_inputs(db, project, row)
    db.add(Approval(organization_id=project.organization_id, project_id=project.id, deployment_id=row.id,
                    reviewer_id=actor.id, binding_digest=row.binding_digest, decision=body.decision))
    transition(db, row, "queued" if body.decision == "approve" else "blocked",
               None if body.decision == "approve" else "approval_rejected")
    audit(db, scope.id, actor, "deployment." + body.decision, str(row.id), project_id=project.id)
    return view(row)


@project_routes.post("/deployments/{deployment_id}/cancel")
def cancel(deployment_id: UUID, db: DB, project: ScopedProject, scope: Scope, actor: Principal):
    scope = lock_workspace_role(db, scope, actor)
    require_role(scope, BUILDERS)
    row = lookup(db, Deployment, project, deployment_id, lock=True)
    if row.requested_by != actor.id and scope.role not in MANAGERS:
        raise Problem(403, "deployment_cancel_denied", "Only the requester or an administrator can cancel.")
    if row.state not in {"awaiting_approval", "queued", "preparing"}:
        raise Problem(409, "deployment_cancel_unavailable", "Cancellation is available before rollout starts.")
    transition(db, row, "cancelled", "cancelled_by_user")
    audit(db, scope.id, actor, "deployment.cancelled", str(row.id), project_id=project.id)
    return view(row)


def event_items(db, project, identity, after):
    rows = db.scalars(scope_query(Event, project).where(Event.deployment_id == identity, Event.sequence > after)
                      .order_by(Event.sequence).limit(100))
    return [{"sequence": row.sequence, "kind": row.kind, "created_at": row.created_at, "data": row.data} for row in rows]


@project_routes.get("/deployments/{deployment_id}/events")
def events(deployment_id: UUID, db: DB, project: ScopedProject, after: Cursor = 0):
    lookup(db, Deployment, project, deployment_id)
    return {"items": event_items(db, project, deployment_id, after)}


@project_routes.get("/deployments/{deployment_id}/stream")
def stream(deployment_id: UUID, request: Request, db: DB, project: ScopedProject, after: Cursor = 0):
    import json

    lookup(db, Deployment, project, deployment_id)
    last = request.headers.get("Last-Event-ID", "")
    if last.isascii() and last.isdecimal() and len(last) < 10:
        after = max(after, int(last))

    def produce():
        nonlocal after
        for _ in range(40):
            try:
                with next_session() as session:
                    user = principal(request, session)
                    workspace_scope(project.organization_id, user, session)
                    current = lookup(session, Deployment, project, deployment_id)
                    rows = event_items(session, project, deployment_id, after)
            except Problem:
                yield "event: access-ended\ndata: {}\n\n"
                return
            for row in rows:
                after = row["sequence"]
                yield f"id: {after}\ndata: {json.dumps(jsonable_encoder(row), ensure_ascii=True)}\n\n"
            if len(rows) < 100:
                if current.state in TERMINAL:
                    yield f'event: finished\ndata: {json.dumps({"state": current.state})}\n\n'
                    return
                yield ": keepalive\n\n"
                time.sleep(1)

    return StreamingResponse(produce(), media_type="text/event-stream", headers={"X-Accel-Buffering": "no"})


class GitHubAuthorizeInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    organization_id: UUID
    project_id: UUID
    target_id: UUID
    environment: str = Field(pattern=r"^(development|preview|testing|staging|production)$")
    commit_sha: str = Field(pattern=r"^[0-9a-f]{40}$")
    provider_run_id: int = Field(gt=0)
    provider_attempt: int = Field(ge=1)


class GitHubReportCheck(BaseModel):
    model_config = ConfigDict(extra="forbid")
    service: str = Field(min_length=1, max_length=40)
    outcome: Literal["passed", "failed"]
    response_status: int | None = Field(default=None, ge=100, le=599)


class GitHubReportInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    deployment_id: UUID
    target_id: UUID
    environment: str = Field(pattern=r"^(development|preview|testing|staging|production)$")
    commit_sha: str = Field(pattern=r"^[0-9a-f]{40}$")
    image_digest: str = Field(default="", max_length=128)
    outcome: Literal["healthy", "failed"]
    checks: list[GitHubReportCheck] = Field(default_factory=list, max_length=24)


def _bearer_token(request: Request) -> str:
    header = request.headers.get("Authorization", "")
    if not header.startswith("Bearer ") or len(header) < 16:
        raise Problem(401, "authorization_header_required", "A Bearer token is required.")
    return header[7:].strip()


@github_routes.post("/authorize")
def github_authorize(body: GitHubAuthorizeInput, request: Request, db: DB) -> dict:
    token = _bearer_token(request)
    found = db.scalar(text(
        "SELECT public.github_deployment_lookup(:org, :proj, :targ, :env, :sha, :run_id, :attempt)"
    ), {
        "org": body.organization_id, "proj": body.project_id, "targ": body.target_id,
        "env": body.environment, "sha": body.commit_sha, "run_id": body.provider_run_id,
        "attempt": body.provider_attempt,
    })
    if not found:
        raise Problem(403, "github_deployment_not_authorized",
                      "No matching approved deployment authorization exists for this GitHub run.")
    context(db, actor=UUID(found["actor_id"]), organization=UUID(found["organization_id"]))
    project = db.scalar(select(Project).where(Project.id == body.project_id,
                                              Project.organization_id == body.organization_id))
    if not project or project.archived_at:
        raise Problem(403, "project_unavailable", "The project is archived or unavailable.")
    deployment = lookup(db, Deployment, project, UUID(found["deployment_id"]), lock=True)
    if deployment.state != "queued" or deployment.expires_at <= now():
        raise Problem(403, "deployment_authorization_unavailable", "The deployment is not in an authorized queued state.")
    repo = db.scalar(scope_query(Repository, project))
    if not repo or repo.provider != "github" or repo.execution_provider != "github-actions":
        raise Problem(403, "repository_unauthorized", "Repository is not authorized for GitHub Actions deployment.")
    claims = verify_github_oidc(token, expected_claims={
        "repository": found["repository_name"],
        "external_repository_id": found["external_repository_id"],
        "commit_sha": body.commit_sha,
        "provider_run_id": body.provider_run_id,
        "provider_attempt": body.provider_attempt,
        "environment": body.environment,
        "branch": repo.branch,
    })

    # Re-verify current actor authority, bound inputs, release integrity, and independent approval
    req_role = db.scalar(select(Membership.role).where(
        Membership.organization_id == project.organization_id, Membership.user_id == deployment.requested_by,
    ))
    if req_role not in (MANAGERS if deployment.rollback_of or body.environment == "production" else BUILDERS):
        raise Problem(403, "delivery_actor_revoked", "The requester lost deployment authority.")
    target, release, configuration, environment, settings = bound_inputs(db, project, deployment)
    approval = db.get(Approval, deployment.id)
    if settings.require_approval or deployment.rollback_of or body.environment == "production":
        if (not approval or approval.reviewer_id == deployment.requested_by or approval.decision != "approve"
                or approval.binding_digest != deployment.binding_digest):
            raise Problem(403, "approval_required", "An independent manager approval is required before deployment.")
        rev_role = db.scalar(select(Membership.role).where(
            Membership.organization_id == project.organization_id, Membership.user_id == approval.reviewer_id,
        ))
        if rev_role not in MANAGERS:
            raise Problem(403, "reviewer_authority_revoked", "The approving reviewer lost manager authority.")

    artifact_checksum = (
        deployment.binding.get("image_archive_digest")
        or deployment.binding.get("application_digest")
        or release.provenance_digest
    )
    lease_token = token_urlsafe(32)
    lease_hash = digest(lease_token)
    jti_hash = hashlib.sha256(str(claims["jti"]).encode()).hexdigest()
    expires_at = min(deployment.expires_at, now() + timedelta(minutes=15))
    auth_row = DeploymentAuthorization(
        organization_id=project.organization_id, project_id=project.id, deployment_id=deployment.id,
        repository_id=UUID(found["repository_id"]), workflow_id=UUID(found["workflow_id"]),
        release_id=release.id, target_id=target.id, configuration_id=configuration.id,
        environment=environment.name, commit_sha=body.commit_sha, workflow_blob=found["workflow_blob"],
        provider_run_id=body.provider_run_id, provider_attempt=body.provider_attempt,
        artifact_checksum=artifact_checksum, approved_action="rollback" if deployment.rollback_of else "deploy",
        oidc_jti_digest=jti_hash, lease_digest=lease_hash, binding_digest=deployment.binding_digest,
        expires_at=expires_at,
    )
    try:
        db.add(auth_row)
        db.flush()
    except IntegrityError as exc:
        raise Problem(409, "oidc_token_replayed", "This GitHub OIDC token has already been used.") from exc
    values = redeem(db, project, deployment, configuration, settings, environment)
    deployment.started_at = deployment.started_at or now()
    record(db, deployment, "deployment.authorized", authorization_id=str(auth_row.id),
           binding_digest=deployment.binding_digest, oidc_sub=claims.get("sub", ""),
           workflow_id=found["workflow_id"], provider_run_id=body.provider_run_id,
           provider_attempt=body.provider_attempt)
    transition(db, deployment, "rolling_back" if deployment.rollback_of else "deploying")
    return {
        "authorization_id": str(auth_row.id),
        "deployment_id": str(deployment.id),
        "lease_token": lease_token,
        "image_digest": deployment.binding.get("image_archive_digest") or "",
        "application_digest": deployment.binding.get("application_digest") or "",
        "expires_at": expires_at.isoformat(),
        "values": values,
    }


@github_routes.post("/report")
def github_report(body: GitHubReportInput, request: Request, db: DB) -> dict:
    token = _bearer_token(request)
    found = db.scalar(text("SELECT public.github_deployment_lease_lookup(:dep, :digest)"), {
        "dep": body.deployment_id, "digest": digest(token),
    })
    if not found:
        raise Problem(403, "deployment_lease_invalid", "The deployment authorization lease is invalid or expired.")
    context(db, actor=UUID(found["actor_id"]), organization=UUID(found["organization_id"]))
    project = db.scalar(select(Project).where(Project.id == UUID(found["project_id"]),
                                              Project.organization_id == UUID(found["organization_id"])))
    deployment = lookup(db, Deployment, project, body.deployment_id, lock=True)
    auth_row = db.get(DeploymentAuthorization, UUID(found["authorization_id"]))
    if auth_row is None or auth_row.used_at is not None or auth_row.expires_at <= now():
        raise Problem(409, "deployment_lease_used", "This deployment lease has already been completed or expired.")
    if deployment.target_id != body.target_id or deployment.binding.get("environment") != body.environment:
        raise Problem(409, "deployment_binding_mismatch", "Deployment report target or environment mismatch.")
    auth_row.used_at = now()
    for check in body.checks:
        record(db, deployment, "deployment.health", **check.model_dump())
    if body.outcome == "healthy" and all(check.outcome == "passed" for check in body.checks):
        transition(db, deployment, "rolled_back" if deployment.rollback_of else "healthy")
    else:
        transition(db, deployment, "failed", "health_failed")
    return {"deployment_id": str(deployment.id), "state": deployment.state}
