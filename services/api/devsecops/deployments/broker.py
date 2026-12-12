"""Private lease broker. Provider commands run only in the enrolled delivery worker."""

import os
from collections.abc import Generator
from datetime import timedelta
from functools import lru_cache
from hmac import compare_digest
from secrets import token_urlsafe
from typing import Annotated
from urllib.parse import urlsplit

from fastapi import Depends, Request, Response
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from ..db import context, engine
from ..errors import Problem
from ..models import Membership, Project
from ..pipelines.state import now
from ..repositories.internal import require_service, service_app
from ..security import digest
from ..workspaces import BUILDERS, MANAGERS
from .contracts import Claim, Lease, Report
from .models import Approval, Deployment, Target
from .state import bound_inputs, record, redeem, transition

app = service_app("Private DevSecOps delivery broker")
LEASE = timedelta(minutes=4)


@lru_cache
def queue_engine():
    return create_engine(os.environ["DELIVERY_QUEUE_DATABASE_URL"], pool_pre_ping=True, hide_parameters=True)


def queue_session() -> Generator[Session, None, None]:
    with Session(queue_engine(), expire_on_commit=False) as session, session.begin():
        yield session


QueueDB = Annotated[Session, Depends(queue_session, scope="function")]


@app.middleware("http")
async def no_store(request: Request, call_next):
    response = await call_next(request)
    response.headers["Cache-Control"] = "no-store"
    return response


def authorize(request, target_id):
    require_service(request, "DELIVERY_WORKER_TOKEN")
    if str(target_id) not in os.environ.get("DELIVERY_WORKER_TARGETS", "").split(","):
        raise Problem(403, "target_not_enrolled", "This worker is not enrolled for the requested target.")


@app.get("/health")
def health():
    return {"status": "available"}


@app.post("/delivery-worker/v1/claim")
def claim(request: Request, body: Claim, db: QueueDB):
    authorize(request, body.target_id)
    rows = db.scalars(select(Deployment).where(
        Deployment.target_id == body.target_id,
        ((Deployment.state.in_(("awaiting_approval", "queued"))) & (Deployment.expires_at <= now()))
        | ((Deployment.state.in_(("preparing", "deploying", "verifying", "rolling_back"))) & (Deployment.lease_until <= now())),
    ).with_for_update(skip_locked=True).limit(20))
    for row in rows:
        if row.state in {"queued", "awaiting_approval"}:
            transition(db, row, "blocked", "authorization_expired")
        else:
            transition(db, row, "failed", "delivery_worker_lease_expired")
    row = db.scalar(select(Deployment).where(
        Deployment.target_id == body.target_id, Deployment.state == "queued", Deployment.expires_at > now(),
    ).order_by(Deployment.created_at, Deployment.id).with_for_update(skip_locked=True).limit(1))
    if row is None:
        return Response(status_code=204)
    token = token_urlsafe(32)
    row.lease_digest, row.lease_until = digest(token), now() + LEASE
    row.started_at = now()
    transition(db, row, "preparing")
    return {"schema_version": 1, "deployment_id": str(row.id), "token": token, "binding": row.binding}


def leased(db, request, body):
    authorize(request, body.target_id)
    row = db.scalar(select(Deployment).where(Deployment.id == body.deployment_id,
                                            Deployment.target_id == body.target_id).with_for_update())
    if not row or not row.lease_digest or not compare_digest(row.lease_digest, digest(body.token)):
        raise Problem(404, "delivery_lease_not_found", "The delivery lease is unavailable.")
    if row.state not in {"preparing", "deploying", "verifying", "rolling_back"} or row.lease_until <= now():
        raise Problem(409, "delivery_lease_closed", "The delivery lease expired or the operation is no longer active.")
    return row


def role(db, row, user_id):
    return db.scalar(select(Membership.role).where(Membership.organization_id == row.organization_id,
                                                   Membership.user_id == user_id))


@app.post("/delivery-worker/v1/begin")
def begin(request: Request, body: Lease, db: QueueDB):
    row = leased(db, request, body)
    if row.state != "preparing":
        raise Problem(409, "delivery_already_started", "This execution lease has already begun rollout.")
    approval = db.get(Approval, row.id)
    try:
        with Session(engine()) as actor_db, actor_db.begin():
            context(actor_db, actor=row.requested_by, organization=row.organization_id)
            project = actor_db.scalar(select(Project).where(Project.id == row.project_id,
                                                             Project.organization_id == row.organization_id))
            if not project or project.archived_at or role(actor_db, row, row.requested_by) not in (
                MANAGERS if row.rollback_of else BUILDERS
            ):
                raise Problem(403, "delivery_actor_revoked", "The requester lost delivery authority.")
            _, _, configuration, environment, settings = bound_inputs(actor_db, project, row)
            if settings.require_approval or row.rollback_of:
                if not approval or approval.reviewer_id == row.requested_by or approval.decision != "approve" or (
                    approval.binding_digest != row.binding_digest
                ):
                    raise Problem(403, "approval_required", "An independent reviewer must approve this binding.")
                with Session(engine()) as reviewer_db, reviewer_db.begin():
                    context(reviewer_db, actor=approval.reviewer_id, organization=row.organization_id)
                    if role(reviewer_db, row, approval.reviewer_id) not in MANAGERS or not reviewer_db.scalar(
                        select(Project.id).where(Project.id == row.project_id, Project.organization_id == row.organization_id)
                    ):
                        raise Problem(403, "reviewer_authority_revoked", "The reviewer lost project approval authority.")
            values = redeem(actor_db, project, row, configuration, settings, environment)
    except Problem as error:
        transition(db, row, "blocked", error.code)
        return {"state": "blocked", "reason": error.code}
    record(db, row, "deployment.authorized", binding_digest=row.binding_digest, approved=approval is not None)
    transition(db, row, "rolling_back" if row.rollback_of else "deploying")
    row.lease_until = now() + LEASE
    return {"state": row.state, "configuration": settings.model_dump(), "values": values}


@app.post("/delivery-worker/v1/report")
def report(request: Request, body: Report, db: QueueDB):
    row = leased(db, request, body)
    if body.phase == "running":
        if row.state not in {"deploying", "rolling_back"} or not body.image_id or body.checks or body.reason:
            raise Problem(409, "delivery_transition_denied", "The provider cannot enter verification from this state.")
        record(db, row, "deployment.image_verified", image_id=body.image_id,
               archive_digest=row.binding["image_archive_digest"])
        transition(db, row, "verifying")
        row.lease_until = now() + LEASE
        return {"state": row.state}
    if row.state != "verifying" and not body.reason:
        raise Problem(409, "delivery_transition_denied", "Health verification is required to complete the deployment.")
    configured = {service["name"]: service for service in db.get(Target, row.target_id).configuration["services"]}
    latest = {}
    for check in body.checks:
        spec = configured.get(check.service)
        endpoint = urlsplit(check.endpoint)
        if not spec or endpoint.scheme != spec["protocol"] or endpoint.port != spec["port"] or (
            endpoint.scheme == "http" and endpoint.path != spec["health_path"]
        ) or (check.outcome == "passed" and (
            check.reason or spec["protocol"] == "http" and not 200 <= (check.response_status or 0) < 300
            or spec["protocol"] == "tcp" and check.response_status is not None
        )):
            raise Problem(422, "invalid_health_evidence", "Health evidence did not match the configured service.")
        latest[check.service] = check.outcome
        record(db, row, "deployment.health", **check.model_dump())
    if body.reason or set(latest) != set(configured) or any(outcome != "passed" for outcome in latest.values()):
        transition(db, row, "failed", body.reason or "health_failed")
    else:
        transition(db, row, "rolled_back" if row.rollback_of else "healthy")
    return {"state": row.state}
