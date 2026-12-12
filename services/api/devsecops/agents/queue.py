import os
from contextlib import contextmanager
from functools import lru_cache
from uuid import UUID

from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from ..db import context, engine
from ..deployments.models import Deployment
from ..errors import Problem
from ..models import Membership, Project
from ..pipelines.models import Run
from ..releases.models import Release
from ..repositories.project_scope import require_active
from ..scanning.models import Finding
from ..workspaces import BUILDERS
from .evidence import Scope


@lru_cache
def queue_engine():
    return create_engine(os.environ["AI_QUEUE_DATABASE_URL"], pool_pre_ping=True, hide_parameters=True)


@contextmanager
def transaction():
    with Session(queue_engine(), expire_on_commit=False) as db, db.begin():
        yield db


def scope_for(project):
    return {"organization_id": project.organization_id, "project_id": project.id}


def evidence_scope(db, project, run_id: UUID | None, finding_id: UUID | None, deployment_id: UUID | None = None) -> Scope:
    scope = Scope(db, project, None, None)
    if run_id:
        scope.run = db.scalar(scope.query(Run).where(Run.id == run_id))
        if scope.run is None:
            raise Problem(404, "execution_not_found", "Pipeline execution not found.")
    if finding_id:
        scope.finding = db.scalar(scope.query(Finding).where(Finding.id == finding_id))
        if scope.finding is None:
            raise Problem(404, "finding_not_found", "Security finding not found.")
    if deployment_id:
        scope.deployment_id = db.scalar(scope.query(Deployment).with_only_columns(Deployment.id)
            .join(Release, Release.id == Deployment.release_id)
            .where(Deployment.id == deployment_id, Release.run_id == run_id))
        if scope.deployment_id is None:
            raise Problem(404, "deployment_not_found", "Deployment not found for this pipeline and project.")
    return scope


@contextmanager
def actor_scope(job):
    with Session(engine(), expire_on_commit=False) as db, db.begin():
        context(db, actor=job.actor_id, organization=job.organization_id)
        membership = db.scalar(select(Membership.role).where(
            Membership.organization_id == job.organization_id, Membership.user_id == job.actor_id,
        ))
        project = db.scalar(select(Project).where(Project.organization_id == job.organization_id, Project.id == job.project_id))
        if not project or membership not in BUILDERS:
            raise Problem(403, "ai_authorization_revoked", "Investigation access was revoked.")
        require_active(project)
        value = (getattr(job, "input", None) or {}).get("deployment_id")
        yield evidence_scope(db, project, job.run_id, job.finding_id, UUID(value) if value else None)


async def call_gateway(path: str, body: dict, timeout=45) -> dict:
    import httpx

    address, secret = os.getenv("AI_GATEWAY_URL"), os.getenv("AI_GATEWAY_TOKEN")
    if not address or not secret:
        raise Problem(503, "model_gateway_unavailable", "The model gateway is unavailable.")
    try:
        async with httpx.AsyncClient(timeout=timeout, trust_env=False, follow_redirects=False) as client:
            response = await client.post(address + path, json=body, headers={"X-Service-Token": secret})
            if not response.is_success:
                message = response.json()
                raise Problem(response.status_code, message.get("code", "model_gateway_unavailable"),
                              "The model gateway could not complete the request.")
            return response.json()
    except (httpx.RequestError, ValueError) as exc:
        raise Problem(503, "model_gateway_unavailable", "The model gateway is unavailable.") from exc
