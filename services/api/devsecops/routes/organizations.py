from datetime import UTC, datetime, timedelta
from secrets import token_urlsafe
from typing import Annotated
from uuid import UUID, uuid4

from fastapi import APIRouter, Query
from sqlalchemy import func, select, text, update
from sqlalchemy.exc import IntegrityError

from ..db import context
from ..errors import Problem
from ..models import Invitation, Membership, Organization, Project, User
from ..repositories.models import Repository
from ..schemas import (
    AuditView,
    InviteAccept,
    InviteCreated,
    InviteView,
    InviteWrite,
    MemberView,
    Overview,
    ProjectView,
    ProjectWrite,
    Role,
    RoleWrite,
    SearchResult,
    Workspace,
    WorkspaceWrite,
)
from ..security import DB, Principal, digest
from ..workspaces import (
    BUILDERS,
    MANAGERS,
    Scope,
    activity,
    audit,
    lock_workspace_role,
    require_role,
    slug,
    workspace_view,
    workspaces,
)

router = APIRouter(tags=["Workspaces"])
scoped = APIRouter(prefix="/organizations/{organization_id}", tags=["Workspaces"])


@router.get("/organizations")
def list_workspaces(db: DB, actor: Principal) -> list[Workspace]:
    return workspaces(db, actor)


@router.post("/organizations", status_code=201)
def create_workspace(body: WorkspaceWrite, db: DB, actor: Principal) -> Workspace:
    workspace_id = uuid4()
    context(db, organization=workspace_id)
    row = Organization(id=workspace_id, slug=f"{slug(body.name)}-{workspace_id.hex[:10]}",
                       name=body.name, created_by=actor.id)
    db.add(row)
    db.flush()
    db.add(Membership(organization_id=row.id, user_id=actor.id, role=Role.OWNER))
    db.flush()
    audit(db, row.id, actor, "workspace.created", row.name)
    return workspace_view(row, Role.OWNER)


@scoped.get("")
def get_workspace(scope: Scope) -> Workspace:
    return scope


@scoped.patch("")
def rename_workspace(body: WorkspaceWrite, db: DB, actor: Principal, scope: Scope) -> Workspace:
    require_role(scope, MANAGERS)
    workspace = db.get(Organization, scope.id)
    workspace.name = body.name
    audit(db, scope.id, actor, "workspace.renamed", workspace.name)
    return workspace_view(workspace, scope.role)


@scoped.get("/memberships")
def members(db: DB, scope: Scope) -> list[MemberView]:
    rows = db.execute(
        select(Membership, User.name, User.email).join(User, User.id == Membership.user_id)
        .where(Membership.organization_id == scope.id).order_by(User.name, User.id)
    )
    return [
        MemberView(user_id=row.user_id, name=name, email=email, role=row.role, created_at=row.created_at)
        for row, name, email in rows
    ]


def can_manage_role(scope: Scope, role: str) -> None:
    require_role(scope, MANAGERS)
    if role == Role.OWNER or (role == Role.ADMIN and scope.role != Role.OWNER):
        raise Problem(403, "protected_role", "Your role cannot manage this workspace role.")


@scoped.patch("/memberships/{user_id}", status_code=204)
def change_role(user_id: UUID, body: RoleWrite, db: DB, actor: Principal, scope: Scope) -> None:
    can_manage_role(scope, body.role)
    scope = lock_workspace_role(db, scope, actor)
    can_manage_role(scope, body.role)
    row = db.get(Membership, (scope.id, user_id))
    if row is None:
        raise Problem(404, "member_not_found", "Member not found.")
    can_manage_role(scope, row.role)
    if row.role == Role.ADMIN and body.role != Role.ADMIN:
        revoke_issued_invitations(db, scope, user_id)
    row.role = body.role
    audit(db, scope.id, actor, "member.role_changed", db.get(User, user_id).name)


@scoped.delete("/memberships/{user_id}", status_code=204)
def remove_member(user_id: UUID, db: DB, actor: Principal, scope: Scope) -> None:
    require_role(scope, MANAGERS)
    scope = lock_workspace_role(db, scope, actor)
    row = db.get(Membership, (scope.id, user_id))
    if row is None:
        raise Problem(404, "member_not_found", "Member not found.")
    can_manage_role(scope, row.role)
    if row.role == Role.ADMIN:
        revoke_issued_invitations(db, scope, user_id)
    audit(db, scope.id, actor, "member.removed", db.get(User, user_id).name)
    db.flush()
    db.delete(row)


@scoped.get("/invitations")
def invitations(db: DB, scope: Scope) -> list[InviteView]:
    require_role(scope, MANAGERS)
    return list(db.scalars(select(Invitation).where(
        Invitation.organization_id == scope.id, Invitation.accepted_at.is_(None),
        Invitation.revoked_at.is_(None), Invitation.expires_at > datetime.now(UTC),
    ).order_by(Invitation.created_at.desc()).limit(100)))


@scoped.post("/invitations", status_code=201)
def create_invitation(body: InviteWrite, db: DB, actor: Principal, scope: Scope) -> InviteCreated:
    can_manage_role(scope, body.role)
    scope = lock_workspace_role(db, scope, actor)
    can_manage_role(scope, body.role)
    email = body.email.casefold()
    existing = db.scalar(
        select(User.id).join(Membership, Membership.user_id == User.id)
        .where(User.email == email, Membership.organization_id == scope.id)
    )
    if existing:
        raise Problem(409, "already_member", "This account is already a member.")
    code = token_urlsafe(32)
    record = Invitation(organization_id=scope.id, issuer_id=actor.id, email=email,
                        role=body.role, token_hash=digest(code), expires_at=datetime.now(UTC) + timedelta(days=3))
    db.add(record)
    db.flush()
    audit(db, scope.id, actor, "invitation.created", f"{Role(body.role).value} invitation")
    return InviteCreated(invitation=InviteView.model_validate(record), code=code)


@scoped.delete("/invitations/{invitation_id}", status_code=204)
def revoke_invitation(invitation_id: UUID, db: DB, actor: Principal, scope: Scope) -> None:
    require_role(scope, MANAGERS)
    row = db.get(Invitation, invitation_id)
    if row is None or row.organization_id != scope.id or row.accepted_at or row.revoked_at:
        raise Problem(404, "invitation_not_found", "Invitation not found.")
    can_manage_role(scope, row.role)
    row.revoked_at = datetime.now(UTC)
    audit(db, scope.id, actor, "invitation.revoked", f"{Role(row.role).value} invitation")


def revoke_issued_invitations(db: DB, scope: Workspace, issuer_id: UUID) -> None:
    db.execute(update(Invitation).where(
        Invitation.organization_id == scope.id, Invitation.issuer_id == issuer_id,
        Invitation.accepted_at.is_(None), Invitation.revoked_at.is_(None),
    ).values(revoked_at=datetime.now(UTC)))


@router.post("/invitations/accept", status_code=201)
def accept_invitation(body: InviteAccept, db: DB, actor: Principal) -> Workspace:
    token_hash = digest(body.code)
    context(db, invite=token_hash)
    now = datetime.now(UTC)
    row = db.scalar(select(Invitation).where(
        Invitation.token_hash == token_hash, Invitation.email == actor.email,
        Invitation.accepted_at.is_(None), Invitation.revoked_at.is_(None), Invitation.expires_at > now,
    ).with_for_update())
    if row is None:
        raise Problem(404, "invitation_invalid", "This invitation is unavailable for your account.")
    context(db, organization=row.organization_id)
    if db.get(Membership, (row.organization_id, actor.id)):
        raise Problem(409, "already_member", "You already belong to this workspace.")
    db.add(Membership(organization_id=row.organization_id, user_id=actor.id, role=row.role))
    try:
        db.flush()
    except IntegrityError as exc:
        raise Problem(409, "already_member", "You already belong to this workspace.") from exc
    db.execute(update(Invitation).where(Invitation.id == row.id).values(accepted_at=now))
    workspace = db.get(Organization, row.organization_id)
    audit(db, workspace.id, actor, "invitation.accepted", actor.name)
    return workspace_view(workspace, row.role)


def project_views(db: DB, rows: list[Project]) -> list[ProjectView]:
    linked = set(db.scalars(select(Repository.project_id).where(
        Repository.project_id.in_([row.id for row in rows]),
    )))
    return [ProjectView.model_validate(row).model_copy(update={"has_repository": row.id in linked}) for row in rows]


@scoped.get("/projects")
def projects(db: DB, scope: Scope) -> list[ProjectView]:
    rows = list(db.scalars(select(Project).where(Project.organization_id == scope.id)
                           .order_by(Project.created_at.desc(), Project.id).limit(100)))
    return project_views(db, rows)


@scoped.get("/projects/{project_id}")
def get_project(project_id: UUID, db: DB, scope: Scope) -> ProjectView:
    row = db.scalar(select(Project).where(Project.id == project_id, Project.organization_id == scope.id))
    if row is None:
        raise Problem(404, "project_not_found", "Project not found.")
    return project_views(db, [row])[0]


@scoped.post("/projects", status_code=201)
def create_project(body: ProjectWrite, db: DB, actor: Principal, scope: Scope) -> ProjectView:
    require_role(scope, BUILDERS)
    project_id = uuid4()
    db.execute(text("SELECT set_config('devsecops.new_project_id', :project, true)"), {"project": str(project_id)})
    row = Project(id=project_id, organization_id=scope.id, name=body.name, slug=slug(body.name),
                  description=body.description, created_by=actor.id)
    db.add(row)
    try:
        db.flush()
    except IntegrityError as exc:
        raise Problem(409, "project_name_in_use", "A project with that name already exists.") from exc
    audit(db, scope.id, actor, "project.created", row.name, project_id=row.id)
    return ProjectView.model_validate(row)


@scoped.get("/audit-logs")
def audit_logs(db: DB, scope: Scope) -> list[AuditView]:
    require_role(scope, MANAGERS)
    return activity(db, scope.id, 100)


@scoped.get("/overview")
def overview(db: DB, scope: Scope) -> Overview:
    project_count = db.scalar(select(func.count()).select_from(Project).where(
        Project.organization_id == scope.id, Project.archived_at.is_(None),
    ))
    member_count = db.scalar(select(func.count()).select_from(Membership)
                             .where(Membership.organization_id == scope.id))
    recent = list(db.scalars(select(Project).where(Project.organization_id == scope.id, Project.archived_at.is_(None))
                             .order_by(Project.created_at.desc(), Project.id).limit(4)))
    return Overview(workspace=scope, project_count=project_count, member_count=member_count,
                    recent_projects=project_views(db, recent), recent_activity=activity(db, scope.id, 5))


@scoped.get("/search")
def search(db: DB, scope: Scope, q: Annotated[str, Query(min_length=1, max_length=100)]) -> list[SearchResult]:
    query = q.strip()
    if not query:
        return []
    rows = db.scalars(select(Project).where(
        Project.organization_id == scope.id, Project.name.icontains(query, autoescape=True),
    ).order_by(Project.name, Project.id).limit(8))
    results = [SearchResult(id=row.id, type="project", name=row.name, workspace_id=scope.id) for row in rows]
    if query.casefold() in scope.name.casefold():
        results.insert(0, SearchResult(id=scope.id, type="workspace", name=scope.name, workspace_id=scope.id))
    return results
