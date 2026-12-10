"""Source control, onboarding, project permissions and encrypted configuration."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "20261210_02"
down_revision = "20261210_01"
branch_labels = None
depends_on = None

def upgrade():
    op.add_column('projects', sa.Column('restricted', sa.Boolean(), server_default='false', nullable=False))
    op.create_unique_constraint('project_org_id', 'projects', ['organization_id', 'id'])
    op.create_table('provider_connections',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('organization_id', sa.Uuid(), nullable=False),
    sa.Column('provider', sa.String(length=8), nullable=False),
    sa.Column('label', sa.String(length=100), nullable=False),
    sa.Column('credential', postgresql.JSONB(none_as_null=True, astext_type=sa.Text()), nullable=True),
    sa.Column('verified_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('revoked_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.CheckConstraint("provider IN ('github', 'gitlab')", name='connection_provider'),
    sa.ForeignKeyConstraint(['organization_id'], ['organizations.id'], ),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('organization_id', 'id', name='connection_org_id')
    )
    op.create_index(op.f('ix_provider_connections_organization_id'), 'provider_connections', ['organization_id'], unique=False)
    op.create_table('project_environments',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('name', sa.String(length=16), nullable=False),
    sa.Column('revision', sa.Integer(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('organization_id', sa.Uuid(), nullable=False),
    sa.Column('project_id', sa.Uuid(), nullable=False),
    sa.CheckConstraint("name IN ('development', 'preview', 'testing', 'staging', 'production')", name='environment_kind'),
    sa.ForeignKeyConstraint(['organization_id', 'project_id'], ['projects.organization_id', 'projects.id'], name='environment_project'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('organization_id', 'project_id', 'id', name='environment_scope_id'),
    sa.UniqueConstraint('organization_id', 'project_id', 'name', name='environment_name')
    )
    op.create_table('project_memberships',
    sa.Column('project_id', sa.Uuid(), nullable=False),
    sa.Column('user_id', sa.Uuid(), nullable=False),
    sa.Column('organization_id', sa.Uuid(), nullable=False),
    sa.ForeignKeyConstraint(['organization_id', 'project_id'], ['projects.organization_id', 'projects.id'], name='project_membership_project'),
    sa.ForeignKeyConstraint(['organization_id', 'user_id'], ['memberships.organization_id', 'memberships.user_id'], name='project_membership_organization_member', ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('project_id', 'user_id')
    )
    op.create_table('repository_connections',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('connection_id', sa.Uuid(), nullable=True),
    sa.Column('provider', sa.String(length=8), nullable=False),
    sa.Column('external_id', sa.String(length=70), nullable=False),
    sa.Column('full_name', sa.String(length=250), nullable=False),
    sa.Column('branch', sa.String(length=250), nullable=False),
    sa.Column('commit_sha', sa.String(length=64), nullable=False),
    sa.Column('root', sa.String(length=250), nullable=False),
    sa.Column('metadata_json', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('organization_id', sa.Uuid(), nullable=False),
    sa.Column('project_id', sa.Uuid(), nullable=False),
    sa.ForeignKeyConstraint(['organization_id', 'connection_id'], ['provider_connections.organization_id', 'provider_connections.id'], name='repository_provider_connection'),
    sa.ForeignKeyConstraint(['organization_id', 'project_id'], ['projects.organization_id', 'projects.id'], name='repository_project'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('organization_id', 'project_id', 'id', name='repository_scope_id'),
    sa.UniqueConstraint('organization_id', 'project_id', name='repository_project_unique')
    )
    op.create_table('detection_reports',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('repository_id', sa.Uuid(), nullable=False),
    sa.Column('commit_sha', sa.String(length=64), nullable=False),
    sa.Column('root', sa.String(length=250), nullable=False),
    sa.Column('payload', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('organization_id', sa.Uuid(), nullable=False),
    sa.Column('project_id', sa.Uuid(), nullable=False),
    sa.ForeignKeyConstraint(['organization_id', 'project_id', 'repository_id'], ['repository_connections.organization_id', 'repository_connections.project_id', 'repository_connections.id'], name='detection_repository'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('organization_id', 'project_id', 'id', name='detection_scope_id')
    )
    op.create_table('environment_variables',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('environment_id', sa.Uuid(), nullable=False),
    sa.Column('name', sa.String(length=128), nullable=False),
    sa.Column('current_version', sa.Integer(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('organization_id', sa.Uuid(), nullable=False),
    sa.Column('project_id', sa.Uuid(), nullable=False),
    sa.ForeignKeyConstraint(['organization_id', 'project_id', 'environment_id'], ['project_environments.organization_id', 'project_environments.project_id', 'project_environments.id'], name='variable_environment'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('organization_id', 'project_id', 'environment_id', 'id', name='variable_scope_id'),
    sa.UniqueConstraint('organization_id', 'project_id', 'environment_id', 'name', name='variable_environment_name')
    )
    op.create_table('repository_webhooks',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('repository_id', sa.Uuid(), nullable=False),
    sa.Column('connection_id', sa.Uuid(), nullable=False),
    sa.Column('provider', sa.String(length=8), nullable=False),
    sa.Column('external_repository_id', sa.String(length=70), nullable=False),
    sa.Column('callback_url', sa.String(length=350), nullable=False),
    sa.Column('encrypted_secret', postgresql.JSONB(none_as_null=True, astext_type=sa.Text()), nullable=True),
    sa.Column('provider_hook_id', sa.String(length=50), nullable=True),
    sa.Column('revoked_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('organization_id', sa.Uuid(), nullable=False),
    sa.Column('project_id', sa.Uuid(), nullable=False),
    sa.ForeignKeyConstraint(['connection_id'], ['provider_connections.id'], ),
    sa.ForeignKeyConstraint(['organization_id', 'project_id', 'repository_id'], ['repository_connections.organization_id', 'repository_connections.project_id', 'repository_connections.id'], name='webhook_repository'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('organization_id', 'project_id', 'id', name='webhook_scope_id')
    )
    op.create_table('secret_audit_logs',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('environment_id', sa.Uuid(), nullable=False),
    sa.Column('actor_id', sa.Uuid(), nullable=False),
    sa.Column('variable_name', sa.String(length=128), nullable=False),
    sa.Column('action', sa.String(length=24), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('organization_id', sa.Uuid(), nullable=False),
    sa.Column('project_id', sa.Uuid(), nullable=False),
    sa.ForeignKeyConstraint(['actor_id'], ['users.id'], ),
    sa.ForeignKeyConstraint(['organization_id', 'project_id', 'environment_id'], ['project_environments.organization_id', 'project_environments.project_id', 'project_environments.id'], name='secret_audit_environment'),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_table('configuration_versions',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('environment_id', sa.Uuid(), nullable=False),
    sa.Column('detection_id', sa.Uuid(), nullable=False),
    sa.Column('number', sa.Integer(), nullable=False),
    sa.Column('snapshot', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column('digest', sa.String(length=64), nullable=False),
    sa.Column('created_by', sa.Uuid(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('organization_id', sa.Uuid(), nullable=False),
    sa.Column('project_id', sa.Uuid(), nullable=False),
    sa.ForeignKeyConstraint(['created_by'], ['users.id'], ),
    sa.ForeignKeyConstraint(['organization_id', 'project_id', 'detection_id'], ['detection_reports.organization_id', 'detection_reports.project_id', 'detection_reports.id'], name='configuration_detection'),
    sa.ForeignKeyConstraint(['organization_id', 'project_id', 'environment_id'], ['project_environments.organization_id', 'project_environments.project_id', 'project_environments.id'], name='configuration_environment'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('organization_id', 'project_id', 'environment_id', 'id', name='configuration_scope_id'),
    sa.UniqueConstraint('organization_id', 'project_id', 'environment_id', 'number', name='configuration_environment_number')
    )
    op.create_table('environment_variable_versions',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('environment_id', sa.Uuid(), nullable=False),
    sa.Column('variable_id', sa.Uuid(), nullable=False),
    sa.Column('number', sa.Integer(), nullable=False),
    sa.Column('sensitive', sa.Boolean(), nullable=False),
    sa.Column('required', sa.Boolean(), nullable=False),
    sa.Column('availability', sa.String(length=8), nullable=False),
    sa.Column('value_id', sa.Uuid(), nullable=True),
    sa.Column('encrypted_value', postgresql.JSONB(none_as_null=True, astext_type=sa.Text()), nullable=True),
    sa.Column('deleted', sa.Boolean(), nullable=False),
    sa.Column('revoked_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('created_by', sa.Uuid(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('organization_id', sa.Uuid(), nullable=False),
    sa.Column('project_id', sa.Uuid(), nullable=False),
    sa.CheckConstraint("availability IN ('build', 'runtime', 'both')", name='variable_availability'),
    sa.CheckConstraint('(encrypted_value IS NULL) = (value_id IS NULL)', name='variable_value_binding'),
    sa.ForeignKeyConstraint(['created_by'], ['users.id'], ),
    sa.ForeignKeyConstraint(['organization_id', 'project_id', 'environment_id', 'variable_id'], ['environment_variables.organization_id', 'environment_variables.project_id', 'environment_variables.environment_id', 'environment_variables.id'], name='variable_version_variable'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('organization_id', 'project_id', 'environment_id', 'id', name='variable_version_scope_id'),
    sa.UniqueConstraint('variable_id', 'number', name='variable_version_number')
    )
    op.create_table('onboarding_drafts',
    sa.Column('project_id', sa.Uuid(), nullable=False),
    sa.Column('revision', sa.Integer(), nullable=False),
    sa.Column('step', sa.Integer(), nullable=False),
    sa.Column('detection_id', sa.Uuid(), nullable=True),
    sa.Column('build', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('organization_id', sa.Uuid(), nullable=False),
    sa.CheckConstraint('step BETWEEN 1 AND 5', name='draft_step'),
    sa.ForeignKeyConstraint(['organization_id', 'project_id', 'detection_id'], ['detection_reports.organization_id', 'detection_reports.project_id', 'detection_reports.id'], name='draft_detection'),
    sa.ForeignKeyConstraint(['organization_id', 'project_id'], ['projects.organization_id', 'projects.id'], name='draft_project'),
    sa.PrimaryKeyConstraint('project_id')
    )
    op.create_table('project_services',
    sa.Column('detection_id', sa.Uuid(), nullable=False),
    sa.Column('ordinal', sa.Integer(), nullable=False),
    sa.Column('root', sa.String(length=250), nullable=False),
    sa.Column('framework', sa.String(length=80), nullable=False),
    sa.Column('organization_id', sa.Uuid(), nullable=False),
    sa.Column('project_id', sa.Uuid(), nullable=False),
    sa.ForeignKeyConstraint(['organization_id', 'project_id', 'detection_id'], ['detection_reports.organization_id', 'detection_reports.project_id', 'detection_reports.id'], name='service_detection'),
    sa.PrimaryKeyConstraint('detection_id', 'ordinal')
    )
    op.create_table('webhook_deliveries',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('receiver_id', sa.Uuid(), nullable=False),
    sa.Column('delivery_id', sa.String(length=128), nullable=False),
    sa.Column('body_digest', sa.String(length=64), nullable=False),
    sa.Column('event', sa.String(length=24), nullable=False),
    sa.Column('ref', sa.String(length=250), nullable=True),
    sa.Column('commit_sha', sa.String(length=64), nullable=True),
    sa.Column('trigger_state', sa.String(length=24), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('organization_id', sa.Uuid(), nullable=False),
    sa.Column('project_id', sa.Uuid(), nullable=False),
    sa.ForeignKeyConstraint(['organization_id', 'project_id', 'receiver_id'], ['repository_webhooks.organization_id', 'repository_webhooks.project_id', 'repository_webhooks.id'], name='delivery_receiver'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('receiver_id', 'body_digest', name='webhook_body_replay'),
    sa.UniqueConstraint('receiver_id', 'delivery_id', name='webhook_provider_delivery')
    )
    op.create_table('configuration_variable_refs',
    sa.Column('environment_id', sa.Uuid(), nullable=False),
    sa.Column('configuration_id', sa.Uuid(), nullable=False),
    sa.Column('version_id', sa.Uuid(), nullable=False),
    sa.Column('organization_id', sa.Uuid(), nullable=False),
    sa.Column('project_id', sa.Uuid(), nullable=False),
    sa.ForeignKeyConstraint(['organization_id', 'project_id', 'environment_id', 'configuration_id'], ['configuration_versions.organization_id', 'configuration_versions.project_id', 'configuration_versions.environment_id', 'configuration_versions.id'], name='configuration_ref_snapshot'),
    sa.ForeignKeyConstraint(['organization_id', 'project_id', 'environment_id', 'version_id'], ['environment_variable_versions.organization_id', 'environment_variable_versions.project_id', 'environment_variable_versions.environment_id', 'environment_variable_versions.id'], name='configuration_ref_variable'),
    sa.PrimaryKeyConstraint('configuration_id', 'version_id')
    )

    op.add_column("audit_logs", sa.Column("project_id", sa.Uuid(), nullable=True))
    op.create_foreign_key("audit_project", "audit_logs", "projects",
                          ["organization_id", "project_id"], ["organization_id", "id"])
    op.execute("""
        UPDATE audit_logs AS event SET project_id = project.id
        FROM projects AS project
        WHERE event.organization_id = project.organization_id
            AND event.action = 'project.created' AND event.subject = project.name
    """)
    enable_scope()

def downgrade():
    remove_scope()
    op.drop_constraint("audit_project", "audit_logs", type_="foreignkey")
    op.drop_column("audit_logs", "project_id")
    op.drop_table('configuration_variable_refs')
    op.drop_table('webhook_deliveries')
    op.drop_table('project_services')
    op.drop_table('onboarding_drafts')
    op.drop_table('environment_variable_versions')
    op.drop_table('configuration_versions')
    op.drop_table('secret_audit_logs')
    op.drop_table('repository_webhooks')
    op.drop_table('environment_variables')
    op.drop_table('detection_reports')
    op.drop_table('repository_connections')
    op.drop_table('project_memberships')
    op.drop_table('project_environments')
    op.drop_index(op.f('ix_provider_connections_organization_id'), table_name='provider_connections')
    op.drop_table('provider_connections')
    op.drop_constraint('project_org_id', 'projects', type_='unique')
    op.drop_column('projects', 'restricted')


PROJECT_TABLES = {
    "repository_connections": "SIU", "detection_reports": "SI", "project_services": "SI",
    "onboarding_drafts": "SIU", "project_environments": "SIU", "environment_variables": "SIU",
    "environment_variable_versions": "SI", "configuration_versions": "SI", "configuration_variable_refs": "SI",
    "project_memberships": "SID", "secret_audit_logs": "SI", "repository_webhooks": "SIU",
    "webhook_deliveries": "S",
}
ORG_SCOPE = "organization_id = public.app_organization()"
PROJECT_SCOPE = f"{ORG_SCOPE} AND public.app_project_visible(organization_id, project_id)"
CAN_EDIT = "public.app_role(organization_id) IN ('owner', 'administrator', 'developer')"
CAN_MANAGE = "public.app_role(organization_id) IN ('owner', 'administrator')"


def enable_scope():
    op.execute("""
        CREATE FUNCTION public.app_project_visible(org uuid, project uuid) RETURNS boolean
        LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog AS $$
            SELECT public.app_role(org) IS NOT NULL AND EXISTS (
                SELECT 1 FROM public.projects p WHERE p.organization_id = org AND p.id = project AND (
                    NOT p.restricted OR public.app_role(org) IN ('owner', 'administrator') OR EXISTS (
                        SELECT 1 FROM public.project_memberships m
                        WHERE m.organization_id = org AND m.project_id = project AND m.user_id = public.app_actor()
                    )
                )
            )
        $$;
        REVOKE ALL ON FUNCTION public.app_project_visible(uuid, uuid) FROM PUBLIC;
        GRANT EXECUTE ON FUNCTION public.app_project_visible(uuid, uuid) TO devsecops_app;
        DROP POLICY projects_read ON public.projects;
        CREATE POLICY projects_read ON public.projects FOR SELECT
            USING (organization_id = public.app_organization()
                   AND (public.app_project_visible(organization_id, id)
                    OR (created_by = public.app_actor()
                        AND id = nullif(current_setting('devsecops.new_project_id', true), '')::uuid)));
        CREATE POLICY projects_update ON public.projects FOR UPDATE
            USING (organization_id = public.app_organization()
                AND public.app_project_visible(organization_id, id)
                AND public.app_role(organization_id) IN ('owner', 'administrator', 'developer'))
            WITH CHECK (organization_id = public.app_organization()
                AND public.app_role(organization_id) IN ('owner', 'administrator', 'developer'));
        GRANT UPDATE (name, restricted) ON public.projects TO devsecops_app;
        DROP POLICY audit_read ON public.audit_logs;
        DROP POLICY audit_insert ON public.audit_logs;
        CREATE POLICY audit_read ON public.audit_logs FOR SELECT
            USING (organization_id = public.app_organization() AND public.app_role(organization_id) IS NOT NULL
                AND (project_id IS NULL OR public.app_project_visible(organization_id, project_id)));
        CREATE POLICY audit_insert ON public.audit_logs FOR INSERT
            WITH CHECK (organization_id = public.app_organization() AND actor_id = public.app_actor()
                AND public.app_role(organization_id) IS NOT NULL
                AND (project_id IS NULL OR public.app_project_visible(organization_id, project_id)));
        ALTER TABLE public.provider_connections ENABLE ROW LEVEL SECURITY;
        ALTER TABLE public.provider_connections FORCE ROW LEVEL SECURITY;
        CREATE POLICY connection_read ON public.provider_connections FOR SELECT
            USING (organization_id = public.app_organization() AND public.app_role(organization_id) IS NOT NULL);
        CREATE POLICY connection_write ON public.provider_connections FOR ALL
            USING (organization_id = public.app_organization()
                AND public.app_role(organization_id) IN ('owner', 'administrator'))
            WITH CHECK (organization_id = public.app_organization()
                AND public.app_role(organization_id) IN ('owner', 'administrator'));
        GRANT SELECT, INSERT ON public.provider_connections TO devsecops_app;
        GRANT UPDATE (credential, revoked_at, verified_at) ON public.provider_connections TO devsecops_app;
    """)
    names = {"S": "SELECT", "I": "INSERT", "U": "UPDATE", "D": "DELETE"}
    for table, privileges in PROJECT_TABLES.items():
        op.execute(f"ALTER TABLE public.{table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE public.{table} FORCE ROW LEVEL SECURITY")
        op.execute(f"CREATE POLICY scope_read ON public.{table} FOR SELECT USING ({PROJECT_SCOPE})")
        manager = table in {"project_memberships", "repository_webhooks"}
        edit = f"({PROJECT_SCOPE}) AND ({CAN_MANAGE if manager else CAN_EDIT})"
        if "I" in privileges:
            op.execute(f"CREATE POLICY scope_insert ON public.{table} FOR INSERT WITH CHECK ({edit})")
        if "U" in privileges:
            op.execute(f"CREATE POLICY scope_update ON public.{table} FOR UPDATE USING ({edit}) WITH CHECK ({edit})")
        if "D" in privileges:
            op.execute(f"CREATE POLICY scope_delete ON public.{table} FOR DELETE USING ({edit})")
        op.execute(f"GRANT {', '.join(names[code] for code in privileges)} ON public.{table} TO devsecops_app")
    op.execute(f"""
        CREATE POLICY version_revoke ON public.environment_variable_versions FOR UPDATE
            USING ({PROJECT_SCOPE} AND {CAN_EDIT}) WITH CHECK ({PROJECT_SCOPE} AND {CAN_EDIT});
        GRANT UPDATE (revoked_at) ON public.environment_variable_versions TO devsecops_app;
    """)
    op.execute("""
        CREATE FUNCTION public.app_receiver(receiver uuid) RETURNS jsonb
        LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog AS $$
            SELECT jsonb_build_object(
                'organization_id', h.organization_id, 'project_id', h.project_id,
                'provider', h.provider, 'external_repository_id', h.external_repository_id,
                'encrypted_secret', h.encrypted_secret
            )
            FROM public.repository_webhooks h
            JOIN public.provider_connections c ON c.id = h.connection_id AND c.organization_id = h.organization_id
            JOIN public.repository_connections r ON r.id = h.repository_id AND r.connection_id = c.id
                AND r.external_id = h.external_repository_id
            WHERE h.id = receiver AND h.revoked_at IS NULL AND h.encrypted_secret IS NOT NULL AND c.revoked_at IS NULL
        $$;
        CREATE FUNCTION public.app_record_delivery(
            receiver uuid, event_id text, event_digest text, event_type text, event_ref text, commit_id text
        ) RETURNS boolean LANGUAGE sql SECURITY DEFINER SET search_path = pg_catalog AS $$
            WITH inserted AS (
                INSERT INTO public.webhook_deliveries (
                    id, organization_id, project_id, receiver_id, delivery_id, body_digest,
                    event, ref, commit_sha, trigger_state
                )
                SELECT gen_random_uuid(), h.organization_id, h.project_id, h.id, event_id, event_digest,
                       event_type, event_ref, commit_id,
                       CASE WHEN event_type = 'ping' THEN 'informational' ELSE 'pending_phase_3' END
                FROM public.repository_webhooks h
                WHERE h.id = receiver AND public.app_receiver(receiver) IS NOT NULL
                ON CONFLICT DO NOTHING
                RETURNING id
            )
            SELECT EXISTS (SELECT 1 FROM inserted)
        $$;
        REVOKE ALL ON FUNCTION public.app_receiver(uuid),
            public.app_record_delivery(uuid, text, text, text, text, text) FROM PUBLIC;
        GRANT EXECUTE ON FUNCTION public.app_receiver(uuid),
            public.app_record_delivery(uuid, text, text, text, text, text) TO devsecops_app;
    """)


def remove_scope():
    op.execute("""
        DROP FUNCTION public.app_record_delivery(uuid, text, text, text, text, text);
        DROP FUNCTION public.app_receiver(uuid);
        DROP POLICY version_revoke ON public.environment_variable_versions;
        DROP POLICY projects_read ON public.projects;
        DROP POLICY projects_update ON public.projects;
        REVOKE UPDATE (name, restricted) ON public.projects FROM devsecops_app;
        DROP POLICY audit_read ON public.audit_logs;
        DROP POLICY audit_insert ON public.audit_logs;
    """)
    for table in PROJECT_TABLES:
        op.execute(f"DROP POLICY scope_read ON public.{table}")
        for privilege, name in (("I", "insert"), ("U", "update"), ("D", "delete")):
            if privilege in PROJECT_TABLES[table]:
                op.execute(f"DROP POLICY scope_{name} ON public.{table}")
    op.execute("""
        DROP FUNCTION public.app_project_visible(uuid, uuid);
        CREATE POLICY projects_read ON public.projects FOR SELECT
            USING (organization_id = public.app_organization() AND public.app_role(organization_id) IS NOT NULL);
        CREATE POLICY audit_read ON public.audit_logs FOR SELECT
            USING (organization_id = public.app_organization() AND public.app_role(organization_id) IS NOT NULL);
        CREATE POLICY audit_insert ON public.audit_logs FOR INSERT
            WITH CHECK (organization_id = public.app_organization() AND actor_id = public.app_actor()
                AND public.app_role(organization_id) IS NOT NULL);
    """)
