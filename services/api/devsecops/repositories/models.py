from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, ForeignKeyConstraint, String, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from ..models import Base, Created

PROJECT_FK = ["organization_id", "project_id"]
PROJECT_REF = ["projects.organization_id", "projects.id"]
ENV_FK = [*PROJECT_FK, "environment_id"]
ENV_REF = ["project_environments.organization_id", "project_environments.project_id", "project_environments.id"]


class ProjectScoped:
    organization_id: Mapped[UUID]
    project_id: Mapped[UUID]


class Connection(Base, Created):
    __tablename__ = "provider_connections"
    __table_args__ = (
        UniqueConstraint("organization_id", "id", name="connection_org_id"),
        CheckConstraint("provider IN ('github', 'gitlab')", name="connection_provider"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column(ForeignKey("organizations.id"), index=True)
    provider: Mapped[str] = mapped_column(String(8))
    label: Mapped[str] = mapped_column(String(100))
    credential: Mapped[dict | None] = mapped_column(JSONB(none_as_null=True))
    webhook_secret: Mapped[dict | None] = mapped_column(JSONB(none_as_null=True))
    installation_meta: Mapped[dict] = mapped_column(JSONB, default=dict, server_default="{}")
    verified_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Repository(Base, Created, ProjectScoped):
    __tablename__ = "repository_connections"
    __table_args__ = (
        ForeignKeyConstraint(PROJECT_FK, PROJECT_REF, name="repository_project"),
        ForeignKeyConstraint(["organization_id", "connection_id"],
                             ["provider_connections.organization_id", "provider_connections.id"],
                             name="repository_provider_connection"),
        UniqueConstraint(*PROJECT_FK, name="repository_project_unique"),
        UniqueConstraint(*PROJECT_FK, "id", name="repository_scope_id"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    connection_id: Mapped[UUID | None]
    provider: Mapped[str] = mapped_column(String(8))
    external_id: Mapped[str] = mapped_column(String(70))
    full_name: Mapped[str] = mapped_column(String(250))
    branch: Mapped[str] = mapped_column(String(250))
    commit_sha: Mapped[str] = mapped_column(String(64))
    root: Mapped[str] = mapped_column(String(250))
    metadata_json: Mapped[dict] = mapped_column(JSONB)
    execution_provider: Mapped[str] = mapped_column(String(16), server_default="local")


class Detection(Base, Created, ProjectScoped):
    __tablename__ = "detection_reports"
    __table_args__ = (
        ForeignKeyConstraint([*PROJECT_FK, "repository_id"], [f"repository_connections.{key}"
                             for key in ("organization_id", "project_id", "id")], name="detection_repository"),
        UniqueConstraint(*PROJECT_FK, "id", name="detection_scope_id"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    repository_id: Mapped[UUID]
    commit_sha: Mapped[str] = mapped_column(String(64))
    root: Mapped[str] = mapped_column(String(250))
    payload: Mapped[dict] = mapped_column(JSONB)


class ProjectService(Base, ProjectScoped):
    __tablename__ = "project_services"
    __table_args__ = (ForeignKeyConstraint(
        [*PROJECT_FK, "detection_id"], [f"detection_reports.{key}" for key in ("organization_id", "project_id", "id")],
        name="service_detection",
    ),)

    detection_id: Mapped[UUID] = mapped_column(primary_key=True)
    ordinal: Mapped[int] = mapped_column(primary_key=True)
    root: Mapped[str] = mapped_column(String(250))
    framework: Mapped[str] = mapped_column(String(80))


class Draft(Base, Created, ProjectScoped):
    __tablename__ = "onboarding_drafts"
    __table_args__ = (
        ForeignKeyConstraint(PROJECT_FK, PROJECT_REF, name="draft_project"),
        ForeignKeyConstraint([*PROJECT_FK, "detection_id"], [f"detection_reports.{key}"
                             for key in ("organization_id", "project_id", "id")], name="draft_detection"),
        CheckConstraint("step BETWEEN 1 AND 5", name="draft_step"),
    )

    project_id: Mapped[UUID] = mapped_column(primary_key=True)
    revision: Mapped[int]
    step: Mapped[int]
    detection_id: Mapped[UUID | None]
    build: Mapped[dict] = mapped_column(JSONB)


class Environment(Base, Created, ProjectScoped):
    __tablename__ = "project_environments"
    __table_args__ = (
        ForeignKeyConstraint(PROJECT_FK, PROJECT_REF, name="environment_project"),
        UniqueConstraint(*PROJECT_FK, "id", name="environment_scope_id"),
        UniqueConstraint(*PROJECT_FK, "name", name="environment_name"),
        CheckConstraint("name IN ('development', 'preview', 'testing', 'staging', 'production')",
                        name="environment_kind"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    name: Mapped[str] = mapped_column(String(16))
    revision: Mapped[int]


class Variable(Base, Created, ProjectScoped):
    __tablename__ = "environment_variables"
    __table_args__ = (
        ForeignKeyConstraint(ENV_FK, ENV_REF, name="variable_environment"),
        UniqueConstraint(*ENV_FK, "id", name="variable_scope_id"),
        UniqueConstraint(*ENV_FK, "name", name="variable_environment_name"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    environment_id: Mapped[UUID]
    name: Mapped[str] = mapped_column(String(128))
    current_version: Mapped[int]


class VariableVersion(Base, Created, ProjectScoped):
    __tablename__ = "environment_variable_versions"
    __table_args__ = (
        ForeignKeyConstraint([*ENV_FK, "variable_id"], [*list(f"environment_variables.{key}"
                             for key in ENV_FK), "environment_variables.id"], name="variable_version_variable"),
        UniqueConstraint(*ENV_FK, "id", name="variable_version_scope_id"),
        UniqueConstraint("variable_id", "number", name="variable_version_number"),
        CheckConstraint("availability IN ('build', 'runtime', 'both')", name="variable_availability"),
        CheckConstraint("(encrypted_value IS NULL) = (value_id IS NULL)", name="variable_value_binding"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    environment_id: Mapped[UUID]
    variable_id: Mapped[UUID]
    number: Mapped[int]
    sensitive: Mapped[bool]
    required: Mapped[bool]
    availability: Mapped[str] = mapped_column(String(8))
    value_id: Mapped[UUID | None]
    encrypted_value: Mapped[dict | None] = mapped_column(JSONB(none_as_null=True))
    deleted: Mapped[bool]
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_by: Mapped[UUID] = mapped_column(ForeignKey("users.id"))


class Configuration(Base, Created, ProjectScoped):
    __tablename__ = "configuration_versions"
    __table_args__ = (
        ForeignKeyConstraint(ENV_FK, ENV_REF, name="configuration_environment"),
        ForeignKeyConstraint([*PROJECT_FK, "detection_id"], [f"detection_reports.{key}"
                             for key in ("organization_id", "project_id", "id")], name="configuration_detection"),
        UniqueConstraint(*ENV_FK, "number", name="configuration_environment_number"),
        UniqueConstraint(*ENV_FK, "id", name="configuration_scope_id"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    environment_id: Mapped[UUID]
    detection_id: Mapped[UUID]
    number: Mapped[int]
    snapshot: Mapped[dict] = mapped_column(JSONB)
    digest: Mapped[str] = mapped_column(String(64))
    created_by: Mapped[UUID] = mapped_column(ForeignKey("users.id"))


class ConfigurationVariable(Base, ProjectScoped):
    __tablename__ = "configuration_variable_refs"
    __table_args__ = (
        ForeignKeyConstraint([*ENV_FK, "configuration_id"], [f"configuration_versions.{key}"
                             for key in (*ENV_FK, "id")], name="configuration_ref_snapshot"),
        ForeignKeyConstraint([*ENV_FK, "version_id"], [f"environment_variable_versions.{key}"
                             for key in (*ENV_FK, "id")], name="configuration_ref_variable"),
    )

    environment_id: Mapped[UUID]
    configuration_id: Mapped[UUID] = mapped_column(primary_key=True)
    version_id: Mapped[UUID] = mapped_column(primary_key=True)


class ProjectMember(Base, ProjectScoped):
    __tablename__ = "project_memberships"
    __table_args__ = (
        ForeignKeyConstraint(PROJECT_FK, PROJECT_REF, name="project_membership_project"),
        ForeignKeyConstraint(["organization_id", "user_id"], ["memberships.organization_id", "memberships.user_id"],
                             name="project_membership_organization_member", ondelete="CASCADE"),
    )

    project_id: Mapped[UUID] = mapped_column(primary_key=True)
    user_id: Mapped[UUID] = mapped_column(primary_key=True)


class SecretAudit(Base, Created, ProjectScoped):
    __tablename__ = "secret_audit_logs"
    __table_args__ = (ForeignKeyConstraint(ENV_FK, ENV_REF, name="secret_audit_environment"),)

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    environment_id: Mapped[UUID]
    actor_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"))
    variable_name: Mapped[str] = mapped_column(String(128))
    action: Mapped[str] = mapped_column(String(24))


class Receiver(Base, Created, ProjectScoped):
    __tablename__ = "repository_webhooks"
    __table_args__ = (
        ForeignKeyConstraint([*PROJECT_FK, "repository_id"], [f"repository_connections.{key}"
                             for key in ("organization_id", "project_id", "id")], name="webhook_repository"),
        UniqueConstraint(*PROJECT_FK, "id", name="webhook_scope_id"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    repository_id: Mapped[UUID]
    connection_id: Mapped[UUID] = mapped_column(ForeignKey("provider_connections.id"))
    provider: Mapped[str] = mapped_column(String(8))
    external_repository_id: Mapped[str] = mapped_column(String(70))
    callback_url: Mapped[str] = mapped_column(String(350))
    encrypted_secret: Mapped[dict | None] = mapped_column(JSONB(none_as_null=True))
    provider_hook_id: Mapped[str | None] = mapped_column(String(50))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Delivery(Base, Created, ProjectScoped):
    __tablename__ = "webhook_deliveries"
    __table_args__ = (
        ForeignKeyConstraint([*PROJECT_FK, "receiver_id"], [f"repository_webhooks.{key}"
                             for key in ("organization_id", "project_id", "id")], name="delivery_receiver"),
        UniqueConstraint("receiver_id", "delivery_id", name="webhook_provider_delivery"),
        UniqueConstraint("receiver_id", "body_digest", name="webhook_body_replay"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    receiver_id: Mapped[UUID]
    delivery_id: Mapped[str] = mapped_column(String(128))
    body_digest: Mapped[str] = mapped_column(String(64))
    event: Mapped[str] = mapped_column(String(24))
    ref: Mapped[str | None] = mapped_column(String(250))
    commit_sha: Mapped[str | None] = mapped_column(String(64))
    trigger_state: Mapped[str] = mapped_column(String(24))


class GitHubAppDelivery(Base, Created):
    __tablename__ = "github_app_deliveries"
    __table_args__ = (
        ForeignKeyConstraint(["organization_id", "connection_id"],
                             ["provider_connections.organization_id", "provider_connections.id"],
                             name="app_delivery_connection"),
        UniqueConstraint("connection_id", "delivery_id", name="github_app_delivery_unique"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    organization_id: Mapped[UUID]
    connection_id: Mapped[UUID]
    delivery_id: Mapped[str] = mapped_column(String(128))
    body_digest: Mapped[str] = mapped_column(String(64))
    event: Mapped[str] = mapped_column(String(32))
    external_repository_id: Mapped[str | None] = mapped_column(String(70))
    ref: Mapped[str | None] = mapped_column(String(250))
    commit_sha: Mapped[str | None] = mapped_column(String(64))
    action: Mapped[str | None] = mapped_column(String(40))
