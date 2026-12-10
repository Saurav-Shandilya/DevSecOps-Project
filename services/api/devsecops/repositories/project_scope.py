from typing import Annotated
from uuid import UUID

from fastapi import Depends
from sqlalchemy import select

from ..errors import Problem
from ..models import Project
from ..security import DB
from ..workspaces import Scope


def current_project(project_id: UUID, scope: Scope, db: DB) -> Project:
    project = db.scalar(select(Project).where(Project.id == project_id, Project.organization_id == scope.id))
    if project is None:
        raise Problem(404, "project_not_found", "Project not found.")
    return project


ScopedProject = Annotated[Project, Depends(current_project)]


def lock_project(db: DB, project: Project) -> None:
    db.scalar(select(Project.id).where(Project.id == project.id).with_for_update(key_share=True))



def require_active(project: Project) -> None:
    if project.archived_at is not None:
        raise Problem(409, "project_archived", "Restore the project before changing its configuration.")
