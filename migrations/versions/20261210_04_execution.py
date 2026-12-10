"""Durable pipeline execution and worker-broker isolation."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "20261210_04"
down_revision = "20261210_03"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table('execution_workers',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('identity', sa.String(length=90), nullable=False),
    sa.Column('profile', sa.String(length=24), nullable=False),
    sa.Column('token_digest', sa.String(length=64), nullable=False),
    sa.Column('expires_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('last_seen_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('token_digest')
    )
    op.create_table('execution_policies',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('number', sa.Integer(), nullable=False),
    sa.Column('rules', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column('created_by', sa.Uuid(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('organization_id', sa.Uuid(), nullable=False),
    sa.Column('project_id', sa.Uuid(), nullable=False),
    sa.ForeignKeyConstraint(['created_by'], ['users.id'], ),
    sa.ForeignKeyConstraint(['organization_id', 'project_id'], ['projects.organization_id', 'projects.id'], name='execution_policy_project'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('organization_id', 'project_id', 'id', name='execution_policy_scope_id'),
    sa.UniqueConstraint('project_id', 'number', name='execution_policy_number')
    )
    op.create_table('pipeline_definitions',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('organization_id', sa.Uuid(), nullable=False),
    sa.Column('project_id', sa.Uuid(), nullable=False),
    sa.ForeignKeyConstraint(['organization_id', 'project_id'], ['projects.organization_id', 'projects.id'], name='pipeline_project'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('organization_id', 'project_id', 'id', name='pipeline_scope_id'),
    sa.UniqueConstraint('organization_id', 'project_id', name='pipeline_project_unique')
    )
    op.create_table('pipeline_versions',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('pipeline_id', sa.Uuid(), nullable=False),
    sa.Column('number', sa.Integer(), nullable=False),
    sa.Column('basis', sa.String(length=64), nullable=False),
    sa.Column('digest', sa.String(length=64), nullable=False),
    sa.Column('graph', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column('service_configurations', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column('created_by', sa.Uuid(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('organization_id', sa.Uuid(), nullable=False),
    sa.Column('project_id', sa.Uuid(), nullable=False),
    sa.ForeignKeyConstraint(['created_by'], ['users.id'], ),
    sa.ForeignKeyConstraint(['organization_id', 'project_id', 'pipeline_id'], ['pipeline_definitions.organization_id', 'pipeline_definitions.project_id', 'pipeline_definitions.id'], name='pipeline_version_definition'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('organization_id', 'project_id', 'id', name='pipeline_version_scope_id'),
    sa.UniqueConstraint('pipeline_id', 'number', name='pipeline_version_number')
    )
    op.create_table('pipeline_stages',
    sa.Column('pipeline_version_id', sa.Uuid(), nullable=False),
    sa.Column('key', sa.String(length=63), nullable=False),
    sa.Column('spec', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column('organization_id', sa.Uuid(), nullable=False),
    sa.Column('project_id', sa.Uuid(), nullable=False),
    sa.ForeignKeyConstraint(['organization_id', 'project_id', 'pipeline_version_id'], ['pipeline_versions.organization_id', 'pipeline_versions.project_id', 'pipeline_versions.id'], name='pipeline_stage_version'),
    sa.PrimaryKeyConstraint('pipeline_version_id', 'key'),
    sa.UniqueConstraint('organization_id', 'project_id', 'pipeline_version_id', 'key', name='pipeline_stage_version_key')
    )
    op.create_table('pipeline_runs',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('pipeline_version_id', sa.Uuid(), nullable=False),
    sa.Column('configuration_id', sa.Uuid(), nullable=False),
    sa.Column('environment_id', sa.Uuid(), nullable=False),
    sa.Column('policy_id', sa.Uuid(), nullable=True),
    sa.Column('policy', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column('source', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column('status', sa.String(length=24), nullable=False),
    sa.Column('trigger', sa.String(length=20), nullable=False),
    sa.Column('requested_by', sa.Uuid(), nullable=False),
    sa.Column('request_key', sa.String(length=90), nullable=False),
    sa.Column('request_digest', sa.String(length=64), nullable=False),
    sa.Column('started_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('completed_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('approved_by', sa.Uuid(), nullable=True),
    sa.Column('failure', sa.String(length=300), nullable=True),
    sa.Column('next_sequence', sa.Integer(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('organization_id', sa.Uuid(), nullable=False),
    sa.Column('project_id', sa.Uuid(), nullable=False),
    sa.CheckConstraint("status IN ('queued','preparing','running','waiting_for_approval','succeeded','failed','blocked','canceled','timed_out')", name='run_status'),
    sa.ForeignKeyConstraint(['approved_by'], ['users.id'], ),
    sa.ForeignKeyConstraint(['organization_id', 'project_id', 'environment_id', 'configuration_id'], ['configuration_versions.organization_id', 'configuration_versions.project_id', 'configuration_versions.environment_id', 'configuration_versions.id'], name='run_configuration'),
    sa.ForeignKeyConstraint(['organization_id', 'project_id', 'pipeline_version_id'], ['pipeline_versions.organization_id', 'pipeline_versions.project_id', 'pipeline_versions.id'], name='run_pipeline_version'),
    sa.ForeignKeyConstraint(['organization_id', 'project_id', 'policy_id'], ['execution_policies.organization_id', 'execution_policies.project_id', 'execution_policies.id'], name='run_execution_policy'),
    sa.ForeignKeyConstraint(['requested_by'], ['users.id'], ),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('organization_id', 'project_id', 'id', name='run_scope_id'),
    sa.UniqueConstraint('organization_id', 'project_id', 'request_key', name='run_idempotency_key')
    )
    op.create_index('run_project_time', 'pipeline_runs', ['organization_id', 'project_id', 'created_at', 'id'], unique=False)
    op.create_index('run_scheduler_status', 'pipeline_runs', ['status', 'created_at'], unique=False)
    op.create_table('pipeline_stage_dependencies',
    sa.Column('pipeline_version_id', sa.Uuid(), nullable=False),
    sa.Column('stage_key', sa.String(length=63), nullable=False),
    sa.Column('depends_on', sa.String(length=63), nullable=False),
    sa.Column('organization_id', sa.Uuid(), nullable=False),
    sa.Column('project_id', sa.Uuid(), nullable=False),
    sa.ForeignKeyConstraint(['organization_id', 'project_id', 'pipeline_version_id', 'depends_on'], ['pipeline_stages.organization_id', 'pipeline_stages.project_id', 'pipeline_stages.pipeline_version_id', 'pipeline_stages.key'], name='dependency_predecessor'),
    sa.ForeignKeyConstraint(['organization_id', 'project_id', 'pipeline_version_id', 'stage_key'], ['pipeline_stages.organization_id', 'pipeline_stages.project_id', 'pipeline_stages.pipeline_version_id', 'pipeline_stages.key'], name='dependency_stage'),
    sa.PrimaryKeyConstraint('pipeline_version_id', 'stage_key', 'depends_on')
    )
    op.create_table('execution_events',
    sa.Column('run_id', sa.Uuid(), nullable=False),
    sa.Column('sequence', sa.Integer(), nullable=False),
    sa.Column('kind', sa.String(length=35), nullable=False),
    sa.Column('data', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('organization_id', sa.Uuid(), nullable=False),
    sa.Column('project_id', sa.Uuid(), nullable=False),
    sa.ForeignKeyConstraint(['organization_id', 'project_id', 'run_id'], ['pipeline_runs.organization_id', 'pipeline_runs.project_id', 'pipeline_runs.id'], name='execution_event_run'),
    sa.PrimaryKeyConstraint('run_id', 'sequence')
    )
    op.create_table('stage_runs',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('run_id', sa.Uuid(), nullable=False),
    sa.Column('key', sa.String(length=63), nullable=False),
    sa.Column('status', sa.String(length=24), nullable=False),
    sa.Column('attempt_count', sa.Integer(), nullable=False),
    sa.Column('started_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('completed_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('failure', sa.String(length=300), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('organization_id', sa.Uuid(), nullable=False),
    sa.Column('project_id', sa.Uuid(), nullable=False),
    sa.CheckConstraint("status IN ('pending','queued','preparing','running','waiting_for_approval','succeeded','failed','blocked','canceled','skipped','timed_out')", name='stage_run_status'),
    sa.ForeignKeyConstraint(['organization_id', 'project_id', 'run_id'], ['pipeline_runs.organization_id', 'pipeline_runs.project_id', 'pipeline_runs.id'], name='stage_run_run'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('organization_id', 'project_id', 'run_id', 'id', name='stage_run_scope_id'),
    sa.UniqueConstraint('run_id', 'key', name='stage_run_key')
    )
    op.create_index('stage_scheduler_status', 'stage_runs', ['status', 'created_at'], unique=False)
    op.create_table('stage_attempts',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('run_id', sa.Uuid(), nullable=False),
    sa.Column('stage_id', sa.Uuid(), nullable=False),
    sa.Column('number', sa.Integer(), nullable=False),
    sa.Column('worker_id', sa.Uuid(), nullable=False),
    sa.Column('status', sa.String(length=24), nullable=False),
    sa.Column('lease_digest', sa.String(length=64), nullable=False),
    sa.Column('lease_until', sa.DateTime(timezone=True), nullable=False),
    sa.Column('finished_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('reason', sa.String(length=300), nullable=True),
    sa.Column('next_log', sa.Integer(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('organization_id', sa.Uuid(), nullable=False),
    sa.Column('project_id', sa.Uuid(), nullable=False),
    sa.CheckConstraint("status IN ('pending','queued','preparing','running','waiting_for_approval','succeeded','failed','blocked','canceled','skipped','timed_out')", name='attempt_status'),
    sa.ForeignKeyConstraint(['organization_id', 'project_id', 'run_id', 'stage_id'], ['stage_runs.organization_id', 'stage_runs.project_id', 'stage_runs.run_id', 'stage_runs.id'], name='attempt_stage_run'),
    sa.ForeignKeyConstraint(['worker_id'], ['execution_workers.id'], ),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('organization_id', 'project_id', 'run_id', 'stage_id', 'id', name='attempt_scope_id'),
    sa.UniqueConstraint('stage_id', 'number', name='attempt_stage_number')
    )
    op.create_index('attempt_lease_recovery', 'stage_attempts', ['status', 'lease_until'], unique=False)
    op.create_table('execution_artifacts',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('run_id', sa.Uuid(), nullable=False),
    sa.Column('stage_id', sa.Uuid(), nullable=False),
    sa.Column('attempt_id', sa.Uuid(), nullable=False),
    sa.Column('filename', sa.String(length=160), nullable=False),
    sa.Column('kind', sa.String(length=22), nullable=False),
    sa.Column('size', sa.Integer(), nullable=False),
    sa.Column('sha256', sa.String(length=64), nullable=False),
    sa.Column('expires_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('storage_key', sa.String(length=160), nullable=False),
    sa.Column('local_bytes', sa.LargeBinary(), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('organization_id', sa.Uuid(), nullable=False),
    sa.Column('project_id', sa.Uuid(), nullable=False),
    sa.ForeignKeyConstraint(['organization_id', 'project_id', 'run_id', 'stage_id', 'attempt_id'], ['stage_attempts.organization_id', 'stage_attempts.project_id', 'stage_attempts.run_id', 'stage_attempts.stage_id', 'stage_attempts.id'], name='execution_artifact_attempt'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('attempt_id', 'kind', 'filename', name='artifact_attempt_name')
    )
    op.create_index('artifact_run_retention', 'execution_artifacts', ['run_id', 'expires_at'], unique=False)
    op.create_table('execution_logs',
    sa.Column('run_id', sa.Uuid(), nullable=False),
    sa.Column('sequence', sa.Integer(), nullable=False),
    sa.Column('stage_id', sa.Uuid(), nullable=False),
    sa.Column('attempt_id', sa.Uuid(), nullable=False),
    sa.Column('level', sa.String(length=9), nullable=False),
    sa.Column('text', sa.String(length=8000), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('organization_id', sa.Uuid(), nullable=False),
    sa.Column('project_id', sa.Uuid(), nullable=False),
    sa.ForeignKeyConstraint(['organization_id', 'project_id', 'run_id', 'stage_id', 'attempt_id'], ['stage_attempts.organization_id', 'stage_attempts.project_id', 'stage_attempts.run_id', 'stage_attempts.stage_id', 'stage_attempts.id'], name='execution_log_attempt'),
    sa.PrimaryKeyConstraint('run_id', 'sequence')
    )
    op.create_index('execution_log_run_cursor', 'execution_logs', ['run_id', 'sequence'], unique=False)
    op.create_table('execution_secret_leases',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('run_id', sa.Uuid(), nullable=False),
    sa.Column('stage_id', sa.Uuid(), nullable=False),
    sa.Column('attempt_id', sa.Uuid(), nullable=False),
    sa.Column('environment_id', sa.Uuid(), nullable=False),
    sa.Column('configuration_id', sa.Uuid(), nullable=False),
    sa.Column('audience', sa.Uuid(), nullable=False),
    sa.Column('purpose', sa.String(length=10), nullable=False),
    sa.Column('versions', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column('expires_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('redeemed_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('organization_id', sa.Uuid(), nullable=False),
    sa.Column('project_id', sa.Uuid(), nullable=False),
    sa.ForeignKeyConstraint(['audience'], ['execution_workers.id'], ),
    sa.ForeignKeyConstraint(['organization_id', 'project_id', 'run_id', 'stage_id', 'attempt_id'], ['stage_attempts.organization_id', 'stage_attempts.project_id', 'stage_attempts.run_id', 'stage_attempts.stage_id', 'stage_attempts.id'], name='secret_lease_attempt'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('attempt_id')
    )
    op.create_table('execution_test_results',
    sa.Column('attempt_id', sa.Uuid(), nullable=False),
    sa.Column('run_id', sa.Uuid(), nullable=False),
    sa.Column('stage_id', sa.Uuid(), nullable=False),
    sa.Column('summary', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('organization_id', sa.Uuid(), nullable=False),
    sa.Column('project_id', sa.Uuid(), nullable=False),
    sa.ForeignKeyConstraint(['organization_id', 'project_id', 'run_id', 'stage_id', 'attempt_id'], ['stage_attempts.organization_id', 'stage_attempts.project_id', 'stage_attempts.run_id', 'stage_attempts.stage_id', 'stage_attempts.id'], name='test_result_attempt'),
    sa.PrimaryKeyConstraint('attempt_id')
    )
    permissions()


def downgrade():
    op.execute("DROP FUNCTION public.execution_source(uuid); DROP FUNCTION public.execution_values(uuid)")
    op.drop_table('execution_test_results')
    op.drop_table('execution_secret_leases')
    op.drop_index('execution_log_run_cursor', table_name='execution_logs')
    op.drop_table('execution_logs')
    op.drop_index('artifact_run_retention', table_name='execution_artifacts')
    op.drop_table('execution_artifacts')
    op.drop_index('attempt_lease_recovery', table_name='stage_attempts')
    op.drop_table('stage_attempts')
    op.drop_index('stage_scheduler_status', table_name='stage_runs')
    op.drop_table('stage_runs')
    op.drop_table('execution_events')
    op.drop_table('pipeline_stage_dependencies')
    op.drop_index('run_scheduler_status', table_name='pipeline_runs')
    op.drop_index('run_project_time', table_name='pipeline_runs')
    op.drop_table('pipeline_runs')
    op.drop_table('pipeline_stages')
    op.drop_table('pipeline_versions')
    op.drop_table('pipeline_definitions')
    op.drop_table('execution_policies')
    op.drop_table('execution_workers')


def permissions():
    op.execute("""
        DO $$ BEGIN
          IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'devsecops_executor') THEN
            CREATE ROLE devsecops_executor NOLOGIN NOSUPERUSER NOBYPASSRLS NOCREATEROLE NOCREATEDB;
          END IF;
        END $$;
        ALTER TABLE public.execution_workers ENABLE ROW LEVEL SECURITY;
        ALTER TABLE public.execution_workers FORCE ROW LEVEL SECURITY;
        CREATE POLICY worker_broker ON public.execution_workers TO devsecops_executor USING (true) WITH CHECK (true);
        GRANT SELECT, INSERT, UPDATE ON public.execution_workers TO devsecops_executor;
    """)
    scope = "organization_id = public.app_organization() AND public.app_project_visible(organization_id, project_id)"
    edit = f"({scope}) AND public.app_role(organization_id) IN ('owner', 'administrator', 'developer')"
    manage = f"({scope}) AND public.app_role(organization_id) IN ('owner', 'administrator')"
    tables = {
        "pipeline_definitions": ("SI", ""),
        "pipeline_versions": ("SI", "S"),
        "pipeline_stages": ("SI", ""),
        "pipeline_stage_dependencies": ("SI", ""),
        "execution_policies": ("SM", ""),
        "pipeline_runs": ("SIU", "SU"),
        "stage_runs": ("SIU", "SU"),
        "stage_attempts": ("S", "SIU"),
        "execution_events": ("SI", "SI"),
        "execution_logs": ("S", "SI"),
        "execution_secret_leases": ("", "SIU"),
        "execution_test_results": ("S", "SI"),
        "execution_artifacts": ("S", "SID"),
    }
    grants = {"S": "SELECT", "I": "INSERT", "U": "UPDATE", "D": "DELETE"}
    for table, (public, broker) in tables.items():
        op.execute(f"ALTER TABLE public.{table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE public.{table} FORCE ROW LEVEL SECURITY")
        if "S" in public:
            op.execute(f"GRANT SELECT ON public.{table} TO devsecops_app")
            op.execute(f"CREATE POLICY user_read ON public.{table} FOR SELECT TO devsecops_app USING ({scope})")
        if "I" in public or "M" in public:
            op.execute(f"GRANT INSERT ON public.{table} TO devsecops_app")
            op.execute(f"CREATE POLICY user_insert ON public.{table} FOR INSERT TO devsecops_app "
                       f"WITH CHECK ({manage if 'M' in public else edit})")
        if "U" in public:
            columns = ("status, started_at, completed_at, approved_by, failure, next_sequence"
                       if table == "pipeline_runs" else "status, completed_at, failure")
            op.execute(f"GRANT UPDATE ({columns}) ON public.{table} TO devsecops_app")
            op.execute(f"CREATE POLICY user_update ON public.{table} FOR UPDATE TO devsecops_app "
                       f"USING ({edit}) WITH CHECK ({edit})")
        if broker:
            op.execute(f"GRANT {', '.join(grants[item] for item in broker)} ON public.{table} TO devsecops_executor")
            op.execute(f"CREATE POLICY broker_access ON public.{table} TO devsecops_executor USING (true) WITH CHECK (true)")
    op.execute("""
        CREATE FUNCTION public.execution_source(target uuid) RETURNS jsonb
        LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog AS $$
          SELECT jsonb_build_object('credential', c.credential, 'connection_id', c.id,
             'revoked', (c.id IS NOT NULL AND (c.revoked_at IS NOT NULL OR c.credential IS NULL)),
             'allowed', p.archived_at IS NULL AND m.role::text IN ('owner','administrator','developer')
                AND (NOT p.restricted OR m.role::text IN ('owner','administrator') OR pm.user_id IS NOT NULL)
                AND (r.source->>'environment' <> 'production' OR m.role::text IN ('owner','administrator')))
          FROM public.pipeline_runs r
          JOIN public.projects p ON (p.organization_id, p.id) = (r.organization_id, r.project_id)
          LEFT JOIN public.memberships m ON (m.organization_id, m.user_id) = (r.organization_id, r.requested_by)
          LEFT JOIN public.project_memberships pm ON (pm.organization_id, pm.project_id, pm.user_id)
                                                     = (r.organization_id, r.project_id, r.requested_by)
          LEFT JOIN public.provider_connections c ON c.organization_id = r.organization_id
             AND c.id = (r.source->>'connection_id')::uuid
          WHERE r.id = target
        $$;
        CREATE FUNCTION public.execution_values(target uuid) RETURNS SETOF jsonb
        LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog AS $$
          SELECT jsonb_build_object('version_id', v.id, 'value_id', v.value_id, 'name', n.name,
                     'variable_id', n.id, 'envelope', v.encrypted_value, 'sensitive', v.sensitive,
                     'revoked', v.revoked_at IS NOT NULL OR v.deleted)
          FROM public.execution_secret_leases l
          JOIN public.stage_attempts a ON a.id = l.attempt_id AND a.worker_id = l.audience
          JOIN public.pipeline_runs r ON r.id = l.run_id AND r.status = 'running'
          JOIN public.configuration_variable_refs cv ON (cv.organization_id, cv.project_id, cv.environment_id, cv.configuration_id)
                = (l.organization_id, l.project_id, l.environment_id, l.configuration_id)
          JOIN public.environment_variable_versions v ON (v.organization_id, v.project_id, v.environment_id, v.id)
                = (cv.organization_id, cv.project_id, cv.environment_id, cv.version_id)
          JOIN public.environment_variables n ON n.id = v.variable_id
          WHERE l.id = target AND l.versions ? v.id::text AND v.availability IN (l.purpose, 'both')
            AND l.expires_at > now() AND a.lease_until > now() AND a.status = 'running'
        $$;
        REVOKE ALL ON FUNCTION public.execution_source(uuid), public.execution_values(uuid) FROM PUBLIC;
        GRANT EXECUTE ON FUNCTION public.execution_source(uuid), public.execution_values(uuid) TO devsecops_executor;
    """)
