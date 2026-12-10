from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    String,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from ..models import Base, Created
from ..pipelines.models import ATTEMPT_FK, ATTEMPT_REF
from ..repositories.models import PROJECT_FK, PROJECT_REF, ProjectScoped


class ScanReport(Base, Created, ProjectScoped):
    __tablename__ = "security_scan_reports"
    __table_args__ = (
        ForeignKeyConstraint(ATTEMPT_FK, ATTEMPT_REF, name="scan_report_attempt"),
        UniqueConstraint(*PROJECT_FK, "id", name="scan_report_scope"),
        UniqueConstraint("attempt_id", name="scan_report_one_per_attempt"),
        CheckConstraint("status IN ('completed','incomplete','unavailable','failed')", name="scan_report_status"),
        Index("scan_report_project_cursor", "organization_id", "project_id", "created_at", "id"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    run_id: Mapped[UUID]
    stage_id: Mapped[UUID]
    attempt_id: Mapped[UUID]
    scanner: Mapped[str] = mapped_column(String(24))
    status: Mapped[str] = mapped_column(String(16))
    version: Mapped[str] = mapped_column(String(80))
    ruleset: Mapped[str] = mapped_column(String(100))
    image_digest: Mapped[str] = mapped_column(String(71))
    subject_digest: Mapped[str] = mapped_column(String(71), server_default="")
    report_digest: Mapped[str] = mapped_column(String(64))
    database_updated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    commit_sha: Mapped[str] = mapped_column(String(64))
    detail: Mapped[str | None] = mapped_column(String(220))
    counts: Mapped[dict] = mapped_column(JSONB)
    components: Mapped[list] = mapped_column(JSONB)


class Finding(Base, Created, ProjectScoped):
    __tablename__ = "security_findings"
    __table_args__ = (
        ForeignKeyConstraint(PROJECT_FK, PROJECT_REF, name="finding_project"),
        UniqueConstraint(*PROJECT_FK, "id", name="finding_scope"),
        UniqueConstraint(*PROJECT_FK, "fingerprint", name="finding_project_fingerprint"),
        CheckConstraint("triage_state IN ('open','in_review')", name="finding_triage_status"),
        Index("finding_org_cursor", "organization_id", "last_seen_at", "id"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    fingerprint: Mapped[str] = mapped_column(String(64))
    category: Mapped[str] = mapped_column(String(20))
    last_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    max_severity: Mapped[int]
    triage_state: Mapped[str] = mapped_column(String(16))
    assignee_id: Mapped[UUID | None] = mapped_column(ForeignKey("users.id"))
    evidence: Mapped[dict] = mapped_column(JSONB)


class Observation(Base, Created, ProjectScoped):
    __tablename__ = "security_observations"
    __table_args__ = (
        ForeignKeyConstraint([*PROJECT_FK, "report_id"], [f"security_scan_reports.{column}"
                             for column in (*PROJECT_FK, "id")], name="observation_report"),
        ForeignKeyConstraint([*PROJECT_FK, "finding_id"], [f"security_findings.{column}"
                             for column in (*PROJECT_FK, "id")], name="observation_finding"),
        UniqueConstraint("report_id", "finding_id", name="observation_once_per_report"),
        Index("observation_finding_cursor", "finding_id", "created_at", "id"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    report_id: Mapped[UUID]
    finding_id: Mapped[UUID]
    evidence: Mapped[dict] = mapped_column(JSONB)


class OrganizationPolicy(Base):
    __tablename__ = "organization_scan_policies"

    organization_id: Mapped[UUID] = mapped_column(ForeignKey("organizations.id"), primary_key=True)
    revision: Mapped[int]
    rules: Mapped[dict] = mapped_column(JSONB)
    updated_by: Mapped[UUID] = mapped_column(ForeignKey("users.id"))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
