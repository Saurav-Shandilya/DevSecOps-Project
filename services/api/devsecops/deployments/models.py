"""Delivery targets, immutable deployment intents and their audited execution."""

from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    String,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from ..models import Base, Created
from ..repositories.models import ENV_FK, ENV_REF, PROJECT_FK, ProjectScoped

ACTIVE = ("awaiting_approval", "queued", "preparing", "deploying", "verifying", "rolling_back")
TERMINAL = ("healthy", "failed", "blocked", "cancelled", "rolled_back")
STATES = ", ".join(f"'{state}'" for state in (*ACTIVE, *TERMINAL))
ACTIVE_SQL = ", ".join(f"'{state}'" for state in ACTIVE)


def reference(table, column, scope=PROJECT_FK):
    return ForeignKeyConstraint([*scope, column], [f"{table}.{key}" for key in (*scope, "id")])


class Target(Base, Created, ProjectScoped):
    __tablename__ = "delivery_targets"
    __table_args__ = (
        ForeignKeyConstraint(ENV_FK, ENV_REF),
        UniqueConstraint(*ENV_FK, "id", name="delivery_target_scope"),
        UniqueConstraint(*ENV_FK, "name", name="delivery_target_name"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    environment_id: Mapped[UUID]
    name: Mapped[str] = mapped_column(String(80))
    provider: Mapped[str] = mapped_column(String(24))
    configuration: Mapped[dict] = mapped_column(JSONB)
    created_by: Mapped[UUID] = mapped_column(ForeignKey("users.id"))


class Deployment(Base, Created, ProjectScoped):
    __tablename__ = "delivery_deployments"
    __table_args__ = (
        reference("delivery_releases", "release_id"),
        reference("delivery_targets", "target_id", ENV_FK),
        reference("configuration_versions", "configuration_id", ENV_FK),
        reference("delivery_deployments", "rollback_of", ENV_FK),
        UniqueConstraint(*ENV_FK, "id", name="delivery_deploy_environment_scope"),
        UniqueConstraint(*PROJECT_FK, "id", name="delivery_deploy_scope"),
        UniqueConstraint(*PROJECT_FK, "request_id", name="delivery_request_idempotency"),
        CheckConstraint(f"state IN ({STATES})", name="delivery_deployment_state"),
        Index("delivery_one_active_per_environment", *ENV_FK, unique=True,
              postgresql_where=text(f"state IN ({ACTIVE_SQL})")),
        Index("delivery_deployment_history", *PROJECT_FK, "created_at", "id"),
        Index("delivery_worker_queue", "target_id", "state", "created_at"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    environment_id: Mapped[UUID]
    target_id: Mapped[UUID]
    release_id: Mapped[UUID]
    configuration_id: Mapped[UUID]
    rollback_of: Mapped[UUID | None]
    request_id: Mapped[UUID]
    requested_by: Mapped[UUID] = mapped_column(ForeignKey("users.id"))
    state: Mapped[str] = mapped_column(String(24))
    binding: Mapped[dict] = mapped_column(JSONB)
    binding_digest: Mapped[str] = mapped_column(String(64))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    lease_digest: Mapped[str | None] = mapped_column(String(64))
    lease_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    reason: Mapped[str | None] = mapped_column(String(64))
    sequence: Mapped[int] = mapped_column(default=0)


class Approval(Base, Created, ProjectScoped):
    __tablename__ = "delivery_approvals"
    __table_args__ = (reference("delivery_deployments", "deployment_id"),)

    deployment_id: Mapped[UUID] = mapped_column(primary_key=True)
    reviewer_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"))
    binding_digest: Mapped[str] = mapped_column(String(64))
    decision: Mapped[str] = mapped_column(String(10))


class Event(Base, Created, ProjectScoped):
    __tablename__ = "delivery_events"
    __table_args__ = (reference("delivery_deployments", "deployment_id"),)

    deployment_id: Mapped[UUID] = mapped_column(primary_key=True)
    sequence: Mapped[int] = mapped_column(primary_key=True)
    kind: Mapped[str] = mapped_column(String(30))
    data: Mapped[dict] = mapped_column(JSONB)


class DeploymentAuthorization(Base, Created, ProjectScoped):
    __tablename__ = "delivery_authorizations"
    __table_args__ = (
        reference("delivery_deployments", "deployment_id"),
        reference("github_workflow_revisions", "workflow_id"),
        UniqueConstraint("oidc_jti_digest", name="delivery_authorization_jti"),
        UniqueConstraint("lease_digest", name="delivery_authorization_lease"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    deployment_id: Mapped[UUID]
    repository_id: Mapped[UUID]
    workflow_id: Mapped[UUID]
    release_id: Mapped[UUID]
    target_id: Mapped[UUID]
    configuration_id: Mapped[UUID]
    environment: Mapped[str] = mapped_column(String(16))
    commit_sha: Mapped[str] = mapped_column(String(64))
    workflow_blob: Mapped[str] = mapped_column(String(40))
    provider_run_id: Mapped[int] = mapped_column(BigInteger)
    provider_attempt: Mapped[int]
    artifact_checksum: Mapped[str] = mapped_column(String(128))
    approved_action: Mapped[str] = mapped_column(String(24))
    oidc_jti_digest: Mapped[str] = mapped_column(String(64))
    lease_digest: Mapped[str] = mapped_column(String(64))
    binding_digest: Mapped[str] = mapped_column(String(64))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
