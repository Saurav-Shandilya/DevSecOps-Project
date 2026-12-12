"""Durable AI records. Project keys are enforced by the database migration."""

from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import (
    BigInteger,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Identity,
    Index,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column
from sqlalchemy.types import UserDefinedType

from ..models import Base, Created
from ..repositories.models import PROJECT_FK, PROJECT_REF, ProjectScoped

SCOPE = ("organization_id", "project_id")


def scoped_reference(table, column):
    return ForeignKeyConstraint([*SCOPE, column], [f"{table}.{key}" for key in (*SCOPE, "id")])


def investigation_reference():
    return ForeignKeyConstraint(
        [*SCOPE, "investigation_id"], [f"ai_investigations.{key}" for key in (*SCOPE, "id")], ondelete="CASCADE",
    )


class Vector(UserDefinedType):
    cache_ok = True

    def get_col_spec(self, **_):
        return "vector"


class Settings(Base):
    __tablename__ = "ai_settings"

    organization_id: Mapped[UUID] = mapped_column(ForeignKey("organizations.id"), primary_key=True)
    actor_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"))
    revision: Mapped[int]
    profile: Mapped[dict] = mapped_column(JSONB)
    credential: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    automatic_since: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    health: Mapped[dict] = mapped_column(JSONB, default=dict)
    routing: Mapped[dict] = mapped_column(JSONB, server_default="{}")


class Conversation(Base, Created, ProjectScoped):
    __tablename__ = "ai_conversations"
    __table_args__ = (ForeignKeyConstraint(PROJECT_FK, PROJECT_REF), UniqueConstraint(*SCOPE, "id"),
                      scoped_reference("pipeline_runs", "run_id"))

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    owner_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"))
    run_id: Mapped[UUID | None]


class Investigation(Base, Created, ProjectScoped):
    __tablename__ = "ai_investigations"
    __table_args__ = (
        ForeignKeyConstraint(PROJECT_FK, PROJECT_REF), UniqueConstraint(*SCOPE, "id"),
        UniqueConstraint(*SCOPE, "request_key"), scoped_reference("pipeline_runs", "run_id"),
        scoped_reference("security_findings", "finding_id"), scoped_reference("ai_conversations", "conversation_id"),
        Index("ai_claim_idx", "state", "lease_until", "created_at"),
        Index("ai_project_activity_idx", *SCOPE, "created_at"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    actor_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"))
    run_id: Mapped[UUID | None]
    finding_id: Mapped[UUID | None]
    conversation_id: Mapped[UUID | None]
    request_key: Mapped[str] = mapped_column(String(160))
    trigger: Mapped[str] = mapped_column(String(40))
    input: Mapped[dict] = mapped_column(JSONB)
    state: Mapped[str] = mapped_column(String(24), default="queued")
    provider_revision: Mapped[int | None]
    model: Mapped[dict] = mapped_column(JSONB, default=dict)
    result: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    error: Mapped[str | None] = mapped_column(String(64))
    usage: Mapped[dict] = mapped_column(JSONB, default=dict)
    fence: Mapped[UUID | None]
    lease_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    attempts: Mapped[int] = mapped_column(default=0)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Task(Base, ProjectScoped):
    __tablename__ = "ai_tasks"
    __table_args__ = (investigation_reference(), UniqueConstraint("investigation_id", "agent"))

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    investigation_id: Mapped[UUID]
    agent: Mapped[str] = mapped_column(String(24))
    state: Mapped[str] = mapped_column(String(24), default="queued")
    dependencies: Mapped[list] = mapped_column(JSONB)
    result: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    error: Mapped[str | None] = mapped_column(String(64))
    usage: Mapped[dict] = mapped_column(JSONB, default=dict)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Event(Base, Created, ProjectScoped):
    __tablename__ = "ai_events"
    __table_args__ = (ForeignKeyConstraint(PROJECT_FK, PROJECT_REF), investigation_reference(),
                      Index("ai_event_replay_idx", "investigation_id", "id"))

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    investigation_id: Mapped[UUID | None]
    actor_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"))
    kind: Mapped[str] = mapped_column(String(32))
    agent: Mapped[str | None] = mapped_column(String(24))
    payload: Mapped[dict] = mapped_column(JSONB, default=dict)


class Evidence(Base, ProjectScoped):
    __tablename__ = "ai_evidence"
    __table_args__ = (investigation_reference(), Index("ai_evidence_investigation_idx", "investigation_id"))

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    investigation_id: Mapped[UUID]
    tool: Mapped[str] = mapped_column(String(44))
    source: Mapped[dict] = mapped_column(JSONB)
    facts: Mapped[dict] = mapped_column(JSONB)


class Document(Base, Created, ProjectScoped):
    __tablename__ = "ai_documents"
    __table_args__ = (
        ForeignKeyConstraint(PROJECT_FK, PROJECT_REF), UniqueConstraint(*SCOPE, "collection", "origin", "revision", "chunk"),
        Index("ai_document_scope_idx", *SCOPE, "collection", "expires_at"),
        Index("ai_document_keyword_idx", text("to_tsvector('simple', content)"), postgresql_using="gin"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    collection: Mapped[str] = mapped_column(String(32))
    origin: Mapped[str] = mapped_column(String(170))
    revision: Mapped[str] = mapped_column(String(80))
    chunk: Mapped[int]
    content: Mapped[str] = mapped_column(Text)
    source: Mapped[dict] = mapped_column(JSONB)
    embedding: Mapped[object | None] = mapped_column(Vector(), nullable=True)
    embedding_model: Mapped[str | None] = mapped_column(String(80))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class ModelProvider(Base, Created):
    __tablename__ = "ai_model_providers"
    __table_args__ = (UniqueConstraint("organization_id", "id", name="ai_model_provider_scope"),)

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column(ForeignKey("organizations.id"), index=True)
    label: Mapped[str] = mapped_column(String(80))
    revision: Mapped[int]
    profile: Mapped[dict] = mapped_column(JSONB)
    credential: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    health: Mapped[dict] = mapped_column(JSONB, default=dict)


class ProjectSharing(Base, ProjectScoped):
    __tablename__ = "ai_project_sharing"
    __table_args__ = (ForeignKeyConstraint(PROJECT_FK, PROJECT_REF, name="ai_sharing_project"),)

    project_id: Mapped[UUID] = mapped_column(primary_key=True)
    allow_external: Mapped[bool]
