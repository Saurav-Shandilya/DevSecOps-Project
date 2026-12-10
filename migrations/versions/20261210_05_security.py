"""Project-scoped scan, finding, and provenance tables."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "20261210_05"
down_revision = "20261210_04"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table('security_findings',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('fingerprint', sa.String(length=64), nullable=False),
    sa.Column('category', sa.String(length=20), nullable=False),
    sa.Column('last_seen_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('max_severity', sa.Integer(), nullable=False),
    sa.Column('triage_state', sa.String(length=16), nullable=False),
    sa.Column('assignee_id', sa.Uuid(), nullable=True),
    sa.Column('evidence', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('organization_id', sa.Uuid(), nullable=False),
    sa.Column('project_id', sa.Uuid(), nullable=False),
    sa.CheckConstraint("triage_state IN ('open','in_review')", name='finding_triage_status'),
    sa.ForeignKeyConstraint(['assignee_id'], ['users.id'], ),
    sa.ForeignKeyConstraint(['organization_id', 'project_id'], ['projects.organization_id', 'projects.id'], name='finding_project'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('organization_id', 'project_id', 'fingerprint', name='finding_project_fingerprint'),
    sa.UniqueConstraint('organization_id', 'project_id', 'id', name='finding_scope')
    )
    op.create_index('finding_org_cursor', 'security_findings', ['organization_id', 'last_seen_at', 'id'], unique=False)
    op.create_table('security_scan_reports',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('run_id', sa.Uuid(), nullable=False),
    sa.Column('stage_id', sa.Uuid(), nullable=False),
    sa.Column('attempt_id', sa.Uuid(), nullable=False),
    sa.Column('scanner', sa.String(length=24), nullable=False),
    sa.Column('status', sa.String(length=16), nullable=False),
    sa.Column('version', sa.String(length=80), nullable=False),
    sa.Column('ruleset', sa.String(length=100), nullable=False),
    sa.Column('image_digest', sa.String(length=71), nullable=False),
    sa.Column('report_digest', sa.String(length=64), nullable=False),
    sa.Column('database_updated_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('commit_sha', sa.String(length=64), nullable=False),
    sa.Column('detail', sa.String(length=220), nullable=True),
    sa.Column('counts', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column('components', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('organization_id', sa.Uuid(), nullable=False),
    sa.Column('project_id', sa.Uuid(), nullable=False),
    sa.CheckConstraint("status IN ('completed','incomplete','unavailable','failed')", name='scan_report_status'),
    sa.ForeignKeyConstraint(['organization_id', 'project_id', 'run_id', 'stage_id', 'attempt_id'], ['stage_attempts.organization_id', 'stage_attempts.project_id', 'stage_attempts.run_id', 'stage_attempts.stage_id', 'stage_attempts.id'], name='scan_report_attempt'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('attempt_id', name='scan_report_one_per_attempt'),
    sa.UniqueConstraint('organization_id', 'project_id', 'id', name='scan_report_scope')
    )
    op.create_index('scan_report_project_cursor', 'security_scan_reports', ['organization_id', 'project_id', 'created_at', 'id'], unique=False)
    op.create_table('security_observations',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('report_id', sa.Uuid(), nullable=False),
    sa.Column('finding_id', sa.Uuid(), nullable=False),
    sa.Column('evidence', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('organization_id', sa.Uuid(), nullable=False),
    sa.Column('project_id', sa.Uuid(), nullable=False),
    sa.ForeignKeyConstraint(['organization_id', 'project_id', 'finding_id'], ['security_findings.organization_id', 'security_findings.project_id', 'security_findings.id'], name='observation_finding'),
    sa.ForeignKeyConstraint(['organization_id', 'project_id', 'report_id'], ['security_scan_reports.organization_id', 'security_scan_reports.project_id', 'security_scan_reports.id'], name='observation_report'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('report_id', 'finding_id', name='observation_once_per_report')
    )
    op.create_index('observation_finding_cursor', 'security_observations', ['finding_id', 'created_at', 'id'], unique=False)
    permissions()


def downgrade():
    op.execute("DROP POLICY security_broker_read ON public.execution_policies")
    op.execute("REVOKE SELECT ON public.execution_policies FROM devsecops_executor")
    op.drop_index('observation_finding_cursor', table_name='security_observations')
    op.drop_table('security_observations')
    op.drop_index('scan_report_project_cursor', table_name='security_scan_reports')
    op.drop_table('security_scan_reports')
    op.drop_index('finding_org_cursor', table_name='security_findings')
    op.drop_table('security_findings')


def permissions():
    scope = "organization_id = public.app_organization() AND public.app_project_visible(organization_id, project_id)"
    edit = f"{scope} AND public.app_role(organization_id) IN ('owner', 'administrator', 'developer')"
    for table in ("security_scan_reports", "security_findings", "security_observations"):
        op.execute(f"ALTER TABLE public.{table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE public.{table} FORCE ROW LEVEL SECURITY")
        op.execute(f"GRANT SELECT ON public.{table} TO devsecops_app")
        op.execute(f"GRANT SELECT, INSERT ON public.{table} TO devsecops_executor")
        op.execute(f"CREATE POLICY security_scope_read ON public.{table} FOR SELECT TO devsecops_app USING ({scope})")
        op.execute(f"CREATE POLICY security_broker_access ON public.{table} TO devsecops_executor "
                   "USING (true) WITH CHECK (true)")
    op.execute("GRANT UPDATE (triage_state, assignee_id) ON public.security_findings TO devsecops_app")
    op.execute("GRANT UPDATE (last_seen_at, max_severity, evidence) ON public.security_findings TO devsecops_executor")
    op.execute(f"CREATE POLICY security_triage ON public.security_findings FOR UPDATE TO devsecops_app "
               f"USING ({edit}) WITH CHECK ({edit})")
    op.execute("GRANT SELECT ON public.execution_policies TO devsecops_executor")
    op.execute("CREATE POLICY security_broker_read ON public.execution_policies FOR SELECT "
               "TO devsecops_executor USING (true)")
