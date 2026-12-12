"""Immutable release records backed by project-scoped pipeline evidence."""

from uuid import UUID, uuid4

from sqlalchemy import CheckConstraint, ForeignKey, ForeignKeyConstraint, Index, String, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from ..models import Base, Created
from ..pipelines.models import RUN_FK, RUN_REF
from ..repositories.models import PROJECT_FK, ProjectScoped


class Release(Base, Created, ProjectScoped):
    __tablename__ = "delivery_releases"
    __table_args__ = (
        ForeignKeyConstraint(RUN_FK, RUN_REF, name="delivery_release_run"),
        UniqueConstraint(*PROJECT_FK, "id", name="delivery_release_scope"),
        UniqueConstraint(*RUN_FK, "application_version", name="delivery_release_run_version"),
        CheckConstraint("state IN ('ready','blocked')", name="delivery_release_state"),
        Index("delivery_release_project_history", *PROJECT_FK, "created_at", "id"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    run_id: Mapped[UUID]
    created_by: Mapped[UUID] = mapped_column(ForeignKey("users.id"))
    application_version: Mapped[str] = mapped_column(String(64))
    state: Mapped[str] = mapped_column(String(16))
    provenance: Mapped[dict] = mapped_column(JSONB)
    provenance_digest: Mapped[str] = mapped_column(String(64))
