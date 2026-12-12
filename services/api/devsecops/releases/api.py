"""Authenticated release reads and packaging requests."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Query
from pydantic import StringConstraints
from sqlalchemy import select

from ..errors import Problem
from ..pipelines.graph import Contract
from ..pipelines.service import lookup_run
from ..pipelines.state import TERMINAL, canonical_digest
from ..repositories.connections import prefix
from ..repositories.project_scope import ScopedProject, lock_project, require_active
from ..security import DB, Principal
from ..workspaces import BUILDERS, Scope, audit, lock_workspace_role, require_role
from .models import Release
from .service import release_provenance, scope_query

project_routes = APIRouter(prefix=prefix + "/projects/{project_id}/releases", tags=["Releases"])
workspace_routes = APIRouter(prefix=prefix, tags=["Releases"])


class Package(Contract):
    run_id: UUID
    application_version: Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9][A-Za-z0-9.+_-]{0,63}$")]


def view(release: Release) -> dict:
    return {"id": release.id, "project_id": release.project_id, "run_id": release.run_id,
            "application_version": release.application_version, "state": release.state,
            "created_at": release.created_at, "provenance_digest": release.provenance_digest,
            "commit_sha": release.provenance["commit_sha"], "policy": release.provenance["policy"]}


def details(release: Release) -> dict:
    return {**view(release), "provenance": release.provenance}


@workspace_routes.get("/releases")
def workspace_releases(db: DB, scope: Scope, limit: Annotated[int, Query(ge=1, le=100)] = 30):
    rows = db.scalars(select(Release).where(Release.organization_id == scope.id)
                      .order_by(Release.created_at.desc(), Release.id).limit(limit))
    return {"items": [view(row) for row in rows]}


@project_routes.get("")
def releases(db: DB, project: ScopedProject, limit: Annotated[int, Query(ge=1, le=100)] = 30):
    rows = db.scalars(scope_query(Release, project).order_by(Release.created_at.desc(), Release.id).limit(limit))
    return {"items": [view(row) for row in rows]}


@project_routes.get("/{release_id}")
def inspect(release_id: UUID, db: DB, project: ScopedProject):
    row = db.scalar(scope_query(Release, project).where(Release.id == release_id))
    if row is None:
        raise Problem(404, "release_not_found", "Release not found.")
    return details(row)


@project_routes.post("", status_code=201)
def package(body: Package, db: DB, project: ScopedProject, scope: Scope, actor: Principal):
    scope = lock_workspace_role(db, scope, actor)
    require_role(scope, BUILDERS)
    lock_project(db, project)
    db.refresh(project)
    require_active(project)
    run = lookup_run(db, project, body.run_id, lock=True)
    existing = db.scalar(scope_query(Release, project).where(
        Release.run_id == run.id, Release.application_version == body.application_version,
    ))
    if existing is not None:
        return details(existing)
    if run.status not in TERMINAL:
        raise Problem(409, "execution_in_progress", "Wait for the pipeline to finish before packaging a release.")
    provenance = release_provenance(db, project, run, body.application_version)
    release = Release(organization_id=project.organization_id, project_id=project.id, run_id=run.id, created_by=actor.id,
                      application_version=body.application_version, provenance=provenance,
                      provenance_digest=canonical_digest(provenance),
                      state="blocked" if provenance["policy"]["blockers"] else "ready")
    db.add(release)
    db.flush()
    audit(db, scope.id, actor, "release." + release.state, str(release.id), project_id=project.id)
    return details(release)
