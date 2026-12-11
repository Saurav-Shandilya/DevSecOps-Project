"""Project-scoped remediation, approval and outcome records."""

from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import (
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    String,
    Text,
    UniqueConstraint,
    func,
    select,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from ..agents.models import scoped_reference
from ..models import Base, Created
from ..repositories.models import PROJECT_FK, PROJECT_REF, ProjectScoped


def scope_key():
    return ForeignKeyConstraint(PROJECT_FK, PROJECT_REF), UniqueConstraint(*PROJECT_FK, "id")


class Proposal(Base, Created, ProjectScoped):
    __tablename__ = "remediation_proposals"
    __table_args__ = (
        *scope_key(), scoped_reference("ai_investigations", "investigation_id"),
        scoped_reference("pipeline_runs", "original_run_id"), scoped_reference("security_findings", "finding_id"),
        UniqueConstraint(*PROJECT_FK, "investigation_id"), Index("remediation_project_activity", *PROJECT_FK, "created_at"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    investigation_id: Mapped[UUID]
    original_run_id: Mapped[UUID]
    finding_id: Mapped[UUID | None]
    requested_by: Mapped[UUID] = mapped_column(ForeignKey("users.id"))
    category: Mapped[str] = mapped_column(String(32))
    state: Mapped[str] = mapped_column(String(24))
    issue: Mapped[dict] = mapped_column(JSONB)
    generation: Mapped[int]
    reason: Mapped[str | None] = mapped_column(String(250))


class Patch(Base, Created, ProjectScoped):
    __tablename__ = "remediation_patches"
    __table_args__ = (
        *scope_key(), scoped_reference("remediation_proposals", "proposal_id"),
        UniqueConstraint("proposal_id", "number"), UniqueConstraint("proposal_id", "checksum"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    proposal_id: Mapped[UUID]
    number: Mapped[int]
    base_sha: Mapped[str] = mapped_column(String(64))
    checksum: Mapped[str] = mapped_column(String(64))
    diff: Mapped[str] = mapped_column(Text)
    files: Mapped[list] = mapped_column(JSONB)
    plan: Mapped[dict] = mapped_column(JSONB)
    validation: Mapped[dict] = mapped_column(JSONB)
    risk: Mapped[str] = mapped_column(String(8))
    model: Mapped[dict] = mapped_column(JSONB)


class Policy(Base, Created, ProjectScoped):
    __tablename__ = "remediation_approval_policies"
    __table_args__ = (*scope_key(), UniqueConstraint(*PROJECT_FK, "revision"))

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    revision: Mapped[int]
    rules: Mapped[dict] = mapped_column(JSONB)


class Approval(Base, Created, ProjectScoped):
    __tablename__ = "remediation_approvals"
    __table_args__ = (
        *scope_key(), scoped_reference("remediation_patches", "patch_id"),
        scoped_reference("security_findings", "finding_id"), scoped_reference("pipeline_runs", "run_id"),
        UniqueConstraint("patch_id"), Index("remediation_approvals_scope", *PROJECT_FK, "state", "created_at"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    patch_id: Mapped[UUID | None]
    finding_id: Mapped[UUID | None]
    run_id: Mapped[UUID | None]
    requested_by: Mapped[UUID] = mapped_column(ForeignKey("users.id"))
    kind: Mapped[str] = mapped_column(String(32))
    risk: Mapped[str] = mapped_column(String(8))
    state: Mapped[str] = mapped_column(String(24))
    binding: Mapped[dict] = mapped_column(JSONB)
    digest: Mapped[str] = mapped_column(String(64))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class Decision(Base, Created, ProjectScoped):
    __tablename__ = "remediation_decisions"
    __table_args__ = (
        *scope_key(), scoped_reference("remediation_approvals", "approval_id"),
        UniqueConstraint("approval_id", "actor_id", "action"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    approval_id: Mapped[UUID]
    actor_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"))
    action: Mapped[str] = mapped_column(String(24))
    comment: Mapped[str] = mapped_column(String(500))


class Attempt(Base, Created, ProjectScoped):
    __tablename__ = "remediation_attempts"
    __table_args__ = (
        *scope_key(), scoped_reference("remediation_approvals", "approval_id"),
        scoped_reference("pipeline_runs", "validation_run_id"),
        UniqueConstraint("approval_id"), UniqueConstraint("validation_run_id"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    approval_id: Mapped[UUID]
    validation_run_id: Mapped[UUID | None]
    capability_id: Mapped[UUID]
    capability_expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    state: Mapped[str] = mapped_column(String(24))
    operation: Mapped[dict] = mapped_column(JSONB)
    verification: Mapped[dict | None] = mapped_column(JSONB)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class FindingReview(Base, Created, ProjectScoped):
    __tablename__ = "remediation_finding_reviews"
    __table_args__ = (
        *scope_key(), scoped_reference("security_findings", "finding_id"),
        scoped_reference("remediation_approvals", "approval_id"),
        scoped_reference("remediation_attempts", "attempt_id"),
        UniqueConstraint("approval_id"), UniqueConstraint("attempt_id"),
        Index("remediation_finding_history", *PROJECT_FK, "finding_id", "created_at"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    finding_id: Mapped[UUID]
    approval_id: Mapped[UUID | None]
    attempt_id: Mapped[UUID | None]
    disposition: Mapped[str] = mapped_column(String(32))
    evidence: Mapped[dict] = mapped_column(JSONB)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Event(Base, Created, ProjectScoped):
    __tablename__ = "remediation_events"
    __table_args__ = (
        *scope_key(), scoped_reference("remediation_proposals", "proposal_id"),
        scoped_reference("remediation_approvals", "approval_id"),
        Index("remediation_event_history", *PROJECT_FK, "created_at"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    proposal_id: Mapped[UUID | None]
    approval_id: Mapped[UUID | None]
    actor_id: Mapped[UUID | None] = mapped_column(ForeignKey("users.id"))
    kind: Mapped[str] = mapped_column(String(40))
    payload: Mapped[dict] = mapped_column(JSONB)


def finding_disposition(finding):
    review = select(FindingReview.disposition).where(
        FindingReview.organization_id == finding.organization_id, FindingReview.project_id == finding.project_id,
        FindingReview.finding_id == finding.id,
        (FindingReview.expires_at.is_(None) | (FindingReview.expires_at > func.now())),
    ).order_by(FindingReview.created_at.desc(), FindingReview.id.desc()).limit(1).scalar_subquery()
    return func.coalesce(review, "open")
