"""Add the immutable, project-scoped release ledger."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "20261210_10"
down_revision = "20261210_09"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "delivery_releases",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("project_id", sa.Uuid(), nullable=False),
        sa.Column("run_id", sa.Uuid(), nullable=False),
        sa.Column("created_by", sa.Uuid(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("application_version", sa.String(64), nullable=False),
        sa.Column("state", sa.String(16), nullable=False),
        sa.Column("provenance", postgresql.JSONB(), nullable=False),
        sa.Column("provenance_digest", sa.String(64), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(
            ["organization_id", "project_id", "run_id"],
            ["pipeline_runs.organization_id", "pipeline_runs.project_id", "pipeline_runs.id"],
            name="delivery_release_run",
        ),
        sa.UniqueConstraint("organization_id", "project_id", "id", name="delivery_release_scope"),
        sa.UniqueConstraint("organization_id", "project_id", "run_id", "application_version",
                            name="delivery_release_run_version"),
        sa.CheckConstraint("state IN ('ready','blocked')", name="delivery_release_state"),
    )
    op.create_index("delivery_release_project_history", "delivery_releases",
                    ["organization_id", "project_id", "created_at", "id"])
    scope = "organization_id = public.app_organization() AND public.app_project_visible(organization_id, project_id)"
    op.execute("ALTER TABLE delivery_releases ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE delivery_releases FORCE ROW LEVEL SECURITY")
    op.execute("GRANT SELECT, INSERT ON delivery_releases TO devsecops_app")
    op.execute(f"CREATE POLICY delivery_release_read ON delivery_releases FOR SELECT TO devsecops_app USING ({scope})")
    op.execute("CREATE POLICY delivery_release_create ON delivery_releases FOR INSERT TO devsecops_app "
               f"WITH CHECK ({scope} AND public.app_role(organization_id) IN ('owner', 'administrator', 'developer') "
               "AND created_by = public.app_actor())")


def downgrade():
    op.drop_table("delivery_releases")
