from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    LargeBinary,
    String,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from ..models import Base, Created
from ..repositories.models import ENV_FK, PROJECT_FK, PROJECT_REF, ProjectScoped

VERSION_FK = [*PROJECT_FK, "pipeline_version_id"]
VERSION_REF = ["pipeline_versions.organization_id", "pipeline_versions.project_id", "pipeline_versions.id"]
RUN_FK = [*PROJECT_FK, "run_id"]
RUN_REF = ["pipeline_runs.organization_id", "pipeline_runs.project_id", "pipeline_runs.id"]
STAGE_FK = [*RUN_FK, "stage_id"]
STAGE_REF = [f"stage_runs.{key}" for key in (*RUN_FK, "id")]
ATTEMPT_FK = [*STAGE_FK, "attempt_id"]
ATTEMPT_REF = [f"stage_attempts.{key}" for key in (*STAGE_FK, "id")]
RUN_STATES = "status IN ('queued','preparing','running','waiting_for_approval','succeeded','failed','blocked','canceled','timed_out')"
STAGE_STATES = "status IN ('pending','queued','preparing','running','waiting_for_approval','succeeded','failed','blocked','canceled','skipped','timed_out')"


class Pipeline(Base, Created, ProjectScoped):
    __tablename__ = "pipeline_definitions"
    __table_args__ = (
        ForeignKeyConstraint(PROJECT_FK, PROJECT_REF, name="pipeline_project"),
        UniqueConstraint(*PROJECT_FK, "id", name="pipeline_scope_id"),
        UniqueConstraint(*PROJECT_FK, name="pipeline_project_unique"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)


class Version(Base, Created, ProjectScoped):
    __tablename__ = "pipeline_versions"
    __table_args__ = (
        ForeignKeyConstraint([*PROJECT_FK, "pipeline_id"], [f"pipeline_definitions.{key}"
                             for key in (*PROJECT_FK, "id")], name="pipeline_version_definition"),
        UniqueConstraint(*PROJECT_FK, "id", name="pipeline_version_scope_id"),
        UniqueConstraint("pipeline_id", "number", name="pipeline_version_number"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    pipeline_id: Mapped[UUID]
    number: Mapped[int]
    basis: Mapped[str] = mapped_column(String(64))
    digest: Mapped[str] = mapped_column(String(64))
    graph: Mapped[dict] = mapped_column(JSONB)
    service_configurations: Mapped[list] = mapped_column(JSONB)
    created_by: Mapped[UUID] = mapped_column(ForeignKey("users.id"))


class PipelineStage(Base, ProjectScoped):
    __tablename__ = "pipeline_stages"
    __table_args__ = (
        ForeignKeyConstraint(VERSION_FK, VERSION_REF, name="pipeline_stage_version"),
        UniqueConstraint(*VERSION_FK, "key", name="pipeline_stage_version_key"),
    )

    pipeline_version_id: Mapped[UUID] = mapped_column(primary_key=True)
    key: Mapped[str] = mapped_column(String(63), primary_key=True)
    spec: Mapped[dict] = mapped_column(JSONB)


class Dependency(Base, ProjectScoped):
    __tablename__ = "pipeline_stage_dependencies"
    __table_args__ = (
        ForeignKeyConstraint([*VERSION_FK, "stage_key"], [f"pipeline_stages.{key}"
                             for key in (*VERSION_FK, "key")], name="dependency_stage"),
        ForeignKeyConstraint([*VERSION_FK, "depends_on"], [f"pipeline_stages.{key}"
                             for key in (*VERSION_FK, "key")], name="dependency_predecessor"),
    )

    pipeline_version_id: Mapped[UUID] = mapped_column(primary_key=True)
    stage_key: Mapped[str] = mapped_column(String(63), primary_key=True)
    depends_on: Mapped[str] = mapped_column(String(63), primary_key=True)


class ExecutionPolicy(Base, Created, ProjectScoped):
    __tablename__ = "execution_policies"
    __table_args__ = (
        ForeignKeyConstraint(PROJECT_FK, PROJECT_REF, name="execution_policy_project"),
        UniqueConstraint(*PROJECT_FK, "id", name="execution_policy_scope_id"),
        UniqueConstraint("project_id", "number", name="execution_policy_number"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    number: Mapped[int]
    rules: Mapped[dict] = mapped_column(JSONB)
    created_by: Mapped[UUID] = mapped_column(ForeignKey("users.id"))


class Worker(Base, Created):
    __tablename__ = "execution_workers"

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    identity: Mapped[str] = mapped_column(String(90))
    profile: Mapped[str] = mapped_column(String(24))
    token_digest: Mapped[str] = mapped_column(String(64), unique=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    last_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class Run(Base, Created, ProjectScoped):
    __tablename__ = "pipeline_runs"
    __table_args__ = (
        ForeignKeyConstraint(VERSION_FK, VERSION_REF, name="run_pipeline_version"),
        ForeignKeyConstraint([*ENV_FK, "configuration_id"], [f"configuration_versions.{key}"
                             for key in (*ENV_FK, "id")], name="run_configuration"),
        ForeignKeyConstraint([*PROJECT_FK, "policy_id"], [f"execution_policies.{key}"
                             for key in (*PROJECT_FK, "id")], name="run_execution_policy"),
        UniqueConstraint(*PROJECT_FK, "id", name="run_scope_id"),
        UniqueConstraint(*PROJECT_FK, "request_key", name="run_idempotency_key"),
        Index("run_project_time", "organization_id", "project_id", "created_at", "id"),
        Index("run_scheduler_status", "status", "created_at"),
        CheckConstraint(RUN_STATES, name="run_status"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    pipeline_version_id: Mapped[UUID]
    configuration_id: Mapped[UUID]
    environment_id: Mapped[UUID]
    policy_id: Mapped[UUID | None]
    policy: Mapped[dict] = mapped_column(JSONB)
    source: Mapped[dict] = mapped_column(JSONB)
    status: Mapped[str] = mapped_column(String(24))
    trigger: Mapped[str] = mapped_column(String(20))
    requested_by: Mapped[UUID] = mapped_column(ForeignKey("users.id"))
    request_key: Mapped[str] = mapped_column(String(90))
    request_digest: Mapped[str] = mapped_column(String(64))
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    approved_by: Mapped[UUID | None] = mapped_column(ForeignKey("users.id"))
    failure: Mapped[str | None] = mapped_column(String(300))
    next_sequence: Mapped[int]


class StageRun(Base, Created, ProjectScoped):
    __tablename__ = "stage_runs"
    __table_args__ = (
        ForeignKeyConstraint(RUN_FK, RUN_REF, name="stage_run_run"),
        UniqueConstraint(*RUN_FK, "id", name="stage_run_scope_id"),
        UniqueConstraint("run_id", "key", name="stage_run_key"),
        Index("stage_scheduler_status", "status", "created_at"),
        CheckConstraint(STAGE_STATES, name="stage_run_status"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    run_id: Mapped[UUID]
    key: Mapped[str] = mapped_column(String(63))
    status: Mapped[str] = mapped_column(String(24))
    attempt_count: Mapped[int]
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    failure: Mapped[str | None] = mapped_column(String(300))


class Attempt(Base, Created, ProjectScoped):
    __tablename__ = "stage_attempts"
    __table_args__ = (
        ForeignKeyConstraint(STAGE_FK, STAGE_REF, name="attempt_stage_run"),
        UniqueConstraint(*STAGE_FK, "id", name="attempt_scope_id"),
        UniqueConstraint("stage_id", "number", name="attempt_stage_number"),
        Index("attempt_lease_recovery", "status", "lease_until"),
        CheckConstraint(STAGE_STATES, name="attempt_status"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    run_id: Mapped[UUID]
    stage_id: Mapped[UUID]
    number: Mapped[int]
    worker_id: Mapped[UUID] = mapped_column(ForeignKey("execution_workers.id"))
    status: Mapped[str] = mapped_column(String(24))
    lease_digest: Mapped[str] = mapped_column(String(64))
    lease_until: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    reason: Mapped[str | None] = mapped_column(String(300))
    next_log: Mapped[int]


class SecretLease(Base, Created, ProjectScoped):
    __tablename__ = "execution_secret_leases"
    __table_args__ = (ForeignKeyConstraint(ATTEMPT_FK, ATTEMPT_REF, name="secret_lease_attempt"),)

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    run_id: Mapped[UUID]
    stage_id: Mapped[UUID]
    attempt_id: Mapped[UUID] = mapped_column(unique=True)
    environment_id: Mapped[UUID]
    configuration_id: Mapped[UUID]
    audience: Mapped[UUID] = mapped_column(ForeignKey("execution_workers.id"))
    purpose: Mapped[str] = mapped_column(String(10))
    versions: Mapped[list] = mapped_column(JSONB)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    redeemed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Event(Base, Created, ProjectScoped):
    __tablename__ = "execution_events"
    __table_args__ = (ForeignKeyConstraint(RUN_FK, RUN_REF, name="execution_event_run"),)

    run_id: Mapped[UUID] = mapped_column(primary_key=True)
    sequence: Mapped[int] = mapped_column(primary_key=True)
    kind: Mapped[str] = mapped_column(String(35))
    data: Mapped[dict] = mapped_column(JSONB)


class Log(Base, Created, ProjectScoped):
    __tablename__ = "execution_logs"
    __table_args__ = (
        ForeignKeyConstraint(ATTEMPT_FK, ATTEMPT_REF, name="execution_log_attempt"),
        Index("execution_log_run_cursor", "run_id", "sequence"),
    )

    run_id: Mapped[UUID] = mapped_column(primary_key=True)
    sequence: Mapped[int] = mapped_column(primary_key=True)
    stage_id: Mapped[UUID]
    attempt_id: Mapped[UUID]
    level: Mapped[str] = mapped_column(String(9))
    text: Mapped[str] = mapped_column(String(8000))


class Result(Base, Created, ProjectScoped):
    __tablename__ = "execution_test_results"
    __table_args__ = (ForeignKeyConstraint(ATTEMPT_FK, ATTEMPT_REF, name="test_result_attempt"),)

    attempt_id: Mapped[UUID] = mapped_column(primary_key=True)
    run_id: Mapped[UUID]
    stage_id: Mapped[UUID]
    summary: Mapped[dict] = mapped_column(JSONB)


class Artifact(Base, Created, ProjectScoped):
    __tablename__ = "execution_artifacts"
    __table_args__ = (
        ForeignKeyConstraint(ATTEMPT_FK, ATTEMPT_REF, name="execution_artifact_attempt"),
        UniqueConstraint("attempt_id", "kind", "filename", name="artifact_attempt_name"),
        Index("artifact_run_retention", "run_id", "expires_at"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    run_id: Mapped[UUID]
    stage_id: Mapped[UUID]
    attempt_id: Mapped[UUID]
    filename: Mapped[str] = mapped_column(String(160))
    kind: Mapped[str] = mapped_column(String(22))
    size: Mapped[int]
    sha256: Mapped[str] = mapped_column(String(64))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    storage_key: Mapped[str] = mapped_column(String(160))
    local_bytes: Mapped[bytes | None] = mapped_column(LargeBinary, deferred=True)
