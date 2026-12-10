from datetime import datetime
from enum import StrEnum
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, EmailStr, Field, StringConstraints

Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]
Password = Annotated[str, StringConstraints(min_length=12, max_length=128)]
Theme = Literal["light", "dark"]


class Role(StrEnum):
    OWNER = "owner"
    ADMIN = "administrator"
    DEVELOPER = "developer"
    REVIEWER = "reviewer"
    VIEWER = "viewer"


AssignableRole = Literal["administrator", "developer", "reviewer", "viewer"]


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True)


class Register(Input):
    name: Name
    email: EmailStr
    password: Password


class Login(Input):
    email: EmailStr
    password: Annotated[str, StringConstraints(min_length=1, max_length=128)]


class ProfileUpdate(Input):
    name: Name


class PreferencesUpdate(Input):
    theme: Theme


class WorkspaceWrite(Input):
    name: Name


class Workspace(BaseModel):
    id: UUID
    name: str
    slug: str
    role: Role
    created_at: datetime


class UserView(BaseModel):
    id: UUID
    name: str
    email: str
    theme: Theme
    workspaces: list[Workspace]
    csrf_token: str


class ProjectWrite(Input):
    name: Name
    description: Annotated[str, StringConstraints(strip_whitespace=True, max_length=280)] = ""


class ProjectView(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    slug: str
    name: str
    description: str
    created_at: datetime
    has_repository: bool = False
    archived_at: datetime | None = None


class InviteWrite(Input):
    email: EmailStr
    role: AssignableRole


class InviteAccept(Input):
    code: Annotated[str, StringConstraints(min_length=43, max_length=43, pattern=r"^[A-Za-z0-9_-]+$")]


class RoleWrite(Input):
    role: AssignableRole


class MemberView(BaseModel):
    user_id: UUID
    name: str
    email: str
    role: Role
    created_at: datetime


class InviteView(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    email: str
    role: Role
    created_at: datetime
    expires_at: datetime


class InviteCreated(BaseModel):
    invitation: InviteView
    code: str


class AuditView(BaseModel):
    id: UUID
    actor_name: str
    action: str
    subject: str
    created_at: datetime


class Overview(BaseModel):
    workspace: Workspace
    project_count: int = Field(ge=0)
    member_count: int = Field(ge=0)
    recent_projects: list[ProjectView]
    recent_activity: list[AuditView]


class SearchResult(BaseModel):
    id: UUID
    type: Literal["project", "workspace"]
    name: str
    workspace_id: UUID


class Health(BaseModel):
    status: Literal["available", "unavailable"]
