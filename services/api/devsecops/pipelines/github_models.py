"""Project-scoped workflow review and GitHub execution bindings."""

from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import (
    BigInteger,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from ..models import Base, Created
from ..repositories.models import ENV_FK, PROJECT_FK, ProjectScoped
from .models import RUN_FK, RUN_REF, VERSION_FK, VERSION_REF


class WorkflowRevision(Base, Created, ProjectScoped):
    __tablename__ = "github_workflow_revisions"
    __table_args__ = (
        ForeignKeyConstraint(VERSION_FK, VERSION_REF, name="github_workflow_version"),
        ForeignKeyConstraint([*PROJECT_FK, "repository_id"], [f"repository_connections.{key}"
                             for key in (*PROJECT_FK, "id")], name="github_workflow_repository"),
        ForeignKeyConstraint(["organization_id", "connection_id"],
                             ["provider_connections.organization_id", "provider_connections.id"],
                             name="github_workflow_connection"),
        UniqueConstraint(*PROJECT_FK, "id", name="github_workflow_scope"),
        Index("github_workflow_project_time", *PROJECT_FK, "created_at"),
    )
    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    pipeline_version_id: Mapped[UUID]
    repository_id: Mapped[UUID]
    connection_id: Mapped[UUID]
    created_by: Mapped[UUID] = mapped_column(ForeignKey("users.id"))
    repository_name: Mapped[str] = mapped_column(String(250))
    external_repository_id: Mapped[str] = mapped_column(String(70))
    branch: Mapped[str] = mapped_column(String(250))
    base_commit: Mapped[str] = mapped_column(String(40))
    base_blob: Mapped[str | None] = mapped_column(String(40))
    digest: Mapped[str] = mapped_column(String(64))
    blob: Mapped[str] = mapped_column(String(40))
    yaml: Mapped[str] = mapped_column(Text)
    policy: Mapped[dict] = mapped_column(JSONB)
    runner: Mapped[dict] = mapped_column(JSONB)
    unavailable: Mapped[dict] = mapped_column(JSONB)
    sync_result: Mapped[dict] = mapped_column(JSONB)


class GitHubExecution(Base, ProjectScoped):
    __tablename__ = "github_executions"
    __table_args__ = (
        ForeignKeyConstraint(RUN_FK, RUN_REF, name="github_execution_run"),
        ForeignKeyConstraint([*PROJECT_FK, "workflow_id"], [f"github_workflow_revisions.{key}"
                             for key in (*PROJECT_FK, "id")], name="github_execution_workflow"),
        UniqueConstraint(*PROJECT_FK, "provider_run_id", name="github_execution_provider_run"),
        Index("github_execution_reconcile", "next_poll_at"),
    )
    run_id: Mapped[UUID] = mapped_column(primary_key=True)
    workflow_id: Mapped[UUID]
    provider_run_id: Mapped[int | None] = mapped_column(BigInteger)
    provider_attempt: Mapped[int | None]
    next_poll_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    dispatch_started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_event_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    rate_limited_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    failures: Mapped[int] = mapped_column(default=0)
    jobs: Mapped[dict] = mapped_column(JSONB, default=dict)
    evidence: Mapped[dict] = mapped_column(JSONB, default=dict)
    action: Mapped[dict | None] = mapped_column(JSONB(none_as_null=True))


class GitHubVariableSync(Base, Created, ProjectScoped):
    __tablename__ = "github_variable_synchronizations"
    __table_args__ = (
        ForeignKeyConstraint([*ENV_FK, "variable_version_id"], [f"environment_variable_versions.{key}"
                             for key in (*ENV_FK, "id")], name="github_variable_version"),
        ForeignKeyConstraint([*PROJECT_FK, "repository_id"], [f"repository_connections.{key}"
                             for key in (*PROJECT_FK, "id")], name="github_variable_repository"),
        ForeignKeyConstraint(["organization_id", "connection_id"],
                             ["provider_connections.organization_id", "provider_connections.id"],
                             name="github_variable_connection"),
        UniqueConstraint(*ENV_FK, "repository_id", "connection_id", "variable_version_id", "destination",
                         name="github_variable_sync_identity"),
    )
    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    environment_id: Mapped[UUID]
    repository_id: Mapped[UUID]
    connection_id: Mapped[UUID]
    variable_version_id: Mapped[UUID]
    actor_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"))
    name: Mapped[str] = mapped_column(String(128))
    destination: Mapped[str] = mapped_column(String(16))
    kind: Mapped[str] = mapped_column(String(10))
    remote_deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
