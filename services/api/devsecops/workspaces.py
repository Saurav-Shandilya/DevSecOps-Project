import re
from typing import Annotated
from uuid import UUID

from fastapi import Depends
from sqlalchemy import select
from sqlalchemy.orm import Session

from .db import context
from .errors import Problem
from .models import AuditLog, Membership, Organization, User
from .schemas import AuditView, Role, Workspace
from .security import DB, Principal


def slug(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", value.lower()).strip("-")[:62] or "workspace"


def workspace_view(workspace: Organization, role: str) -> Workspace:
    return Workspace(
        id=workspace.id, name=workspace.name, slug=workspace.slug,
        role=Role(role), created_at=workspace.created_at,
    )


def workspaces(db: Session, actor: User) -> list[Workspace]:
    rows = db.execute(
        select(Organization, Membership.role).join(Membership, Membership.organization_id == Organization.id)
        .where(Membership.user_id == actor.id).order_by(Organization.name, Organization.id)
    )
    return [workspace_view(workspace, role) for workspace, role in rows]


def workspace_scope(organization_id: UUID, actor: Principal, db: DB) -> Workspace:
    row = db.execute(
        select(Organization, Membership.role).join(Membership, Membership.organization_id == Organization.id)
        .where(Membership.user_id == actor.id, Membership.organization_id == organization_id)
    ).one_or_none()
    if row is None:
        raise Problem(404, "workspace_not_found", "Workspace not found.")
    context(db, organization=organization_id)
    return workspace_view(*row)


Scope = Annotated[Workspace, Depends(workspace_scope)]
MANAGERS = {Role.OWNER, Role.ADMIN}
BUILDERS = {*MANAGERS, Role.DEVELOPER}


def require_role(scope: Workspace, allowed: set[Role]) -> None:
    if scope.role not in allowed:
        raise Problem(403, "permission_denied", "Your workspace role does not allow this action.")


def lock_workspace_role(db: Session, scope: Workspace, actor: User) -> Workspace:
    db.scalar(select(Organization.id).where(Organization.id == scope.id).with_for_update())
    role = db.scalar(
        select(Membership.role).where(Membership.organization_id == scope.id, Membership.user_id == actor.id)
    )
    if role is None:
        raise Problem(404, "workspace_not_found", "Workspace not found.")
    return scope.model_copy(update={"role": Role(role)})


def audit(db: Session, organization_id: UUID, actor: User, action: str, subject: str,
          *, project_id: UUID | None = None) -> None:
    db.add(AuditLog(organization_id=organization_id, project_id=project_id, actor_id=actor.id,
                    action=action, subject=subject))


def activity(db: Session, workspace_id: UUID, limit: int, *, project_id: UUID | None = None) -> list[AuditView]:
    statement = (
        select(AuditLog, User.name).join(User, User.id == AuditLog.actor_id)
        .where(AuditLog.organization_id == workspace_id)
    )
    if project_id is not None:
        statement = statement.where(AuditLog.project_id == project_id)
    rows = db.execute(statement.order_by(AuditLog.created_at.desc(), AuditLog.id).limit(limit))
    return [
        AuditView(id=event.id, actor_name=name, action=event.action, subject=event.subject,
                  created_at=event.created_at)
        for event, name in rows
    ]
