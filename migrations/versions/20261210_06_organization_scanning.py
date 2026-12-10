"""Workspace-owned scanner requirements and severity thresholds."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "20261210_06"
down_revision = "20261210_05"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "organization_scan_policies",
        sa.Column("organization_id", sa.Uuid(), sa.ForeignKey("organizations.id"), primary_key=True),
        sa.Column("revision", sa.Integer(), nullable=False),
        sa.Column("rules", postgresql.JSONB(), nullable=False),
        sa.Column("updated_by", sa.Uuid(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.execute("""
        ALTER TABLE public.organization_scan_policies ENABLE ROW LEVEL SECURITY;
        ALTER TABLE public.organization_scan_policies FORCE ROW LEVEL SECURITY;
        GRANT SELECT, INSERT ON public.organization_scan_policies TO devsecops_app;
        GRANT UPDATE (revision, rules, updated_by, updated_at) ON public.organization_scan_policies TO devsecops_app;
        GRANT SELECT ON public.organization_scan_policies TO devsecops_executor;
        CREATE POLICY scan_policy_read ON public.organization_scan_policies FOR SELECT TO devsecops_app
          USING (organization_id = public.app_organization() AND public.app_role(organization_id) IS NOT NULL);
        CREATE POLICY scan_policy_manage ON public.organization_scan_policies FOR ALL TO devsecops_app
          USING (organization_id = public.app_organization()
                 AND public.app_role(organization_id) IN ('owner','administrator'))
          WITH CHECK (organization_id = public.app_organization()
                 AND public.app_role(organization_id) IN ('owner','administrator'));
        CREATE POLICY scan_policy_broker_read ON public.organization_scan_policies FOR SELECT TO devsecops_executor
          USING (true);
    """)


def downgrade():
    op.drop_table("organization_scan_policies")
