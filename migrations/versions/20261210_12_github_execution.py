"""Add GitHub workflow reviews and execution bindings without rewriting runs."""

import sqlalchemy as sa
from alembic import op

from devsecops.pipelines.github_models import GitHubExecution, WorkflowRevision

revision = "20261210_12"
down_revision = "20261210_11"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("repository_connections", sa.Column("execution_provider", sa.String(16),
                                                      server_default="local", nullable=False))
    op.create_check_constraint("repository_execution_provider", "repository_connections",
                               "execution_provider IN ('local', 'github-actions')")
    op.execute("GRANT UPDATE (execution_provider) ON repository_connections TO devsecops_app")
    scope = "organization_id = public.app_organization() AND public.app_project_visible(organization_id, project_id)"
    for model, roles, updates in (
        (WorkflowRevision, "'owner', 'administrator'", "sync_result"),
        (GitHubExecution, "'owner', 'administrator', 'developer'", "action, next_poll_at"),
    ):
        model.__table__.create(op.get_bind())
        table = model.__tablename__
        edit = f"{scope} AND public.app_role(organization_id) IN ({roles})"
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
        op.execute(f"GRANT SELECT, INSERT, UPDATE ({updates}) ON {table} TO devsecops_app")
        op.execute(f"CREATE POLICY github_read ON {table} FOR SELECT TO devsecops_app USING ({scope})")
        op.execute(f"CREATE POLICY github_insert ON {table} FOR INSERT TO devsecops_app WITH CHECK ({edit})")
        op.execute(f"CREATE POLICY github_update ON {table} FOR UPDATE TO devsecops_app USING ({edit}) WITH CHECK ({edit})")
        op.execute(f"GRANT SELECT ON {table} TO devsecops_executor")
        op.execute(f"CREATE POLICY github_broker_read ON {table} FOR SELECT TO devsecops_executor USING (true)")
    op.execute("GRANT UPDATE ON github_executions TO devsecops_executor")
    op.execute("CREATE POLICY github_broker_update ON github_executions FOR UPDATE TO devsecops_executor "
               "USING (true) WITH CHECK (true)")

    op.execute("""
        CREATE FUNCTION public.github_execution_source(target uuid, check_action boolean) RETURNS jsonb
        LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog AS $$
          SELECT j || jsonb_build_object('allowed', (j->>'allowed')::boolean AND CASE WHEN NOT check_action THEN true
              ELSE a.role::text IN ('owner','administrator','developer')
                AND (NOT p.restricted OR a.role::text IN ('owner','administrator') OR pm.user_id IS NOT NULL)
              END)
          FROM public.github_executions x
          JOIN public.github_workflow_revisions w ON (w.organization_id, w.project_id, w.id)
             = (x.organization_id, x.project_id, x.workflow_id)
          JOIN public.repository_connections r ON (r.organization_id, r.project_id, r.id)
             = (w.organization_id, w.project_id, w.repository_id)
          JOIN public.projects p ON (p.organization_id, p.id) = (x.organization_id, x.project_id)
          LEFT JOIN public.memberships a ON a.organization_id = p.organization_id AND a.user_id = (x.action->>'actor')::uuid
          LEFT JOIN public.project_memberships pm ON (pm.organization_id, pm.project_id, pm.user_id)
             = (p.organization_id, p.id, a.user_id)
          CROSS JOIN LATERAL public.execution_source(target) AS source_scope(j)
          WHERE x.run_id = target AND r.connection_id = w.connection_id AND (j->>'connection_id')::uuid = w.connection_id
            AND r.external_id = w.external_repository_id AND r.provider = 'github' AND r.full_name = w.repository_name
        $$;
        REVOKE ALL ON FUNCTION public.github_execution_source(uuid, boolean) FROM PUBLIC;
        GRANT EXECUTE ON FUNCTION public.github_execution_source(uuid, boolean) TO devsecops_executor;
        CREATE FUNCTION public.github_wake_run(receiver uuid, github_run bigint, attempt integer) RETURNS void
        LANGUAGE sql SECURITY DEFINER SET search_path = pg_catalog AS $$
          UPDATE public.github_executions x SET next_poll_at = now()
          FROM public.repository_webhooks h
          JOIN public.github_workflow_revisions w ON (w.organization_id, w.project_id, w.repository_id, w.connection_id)
             = (h.organization_id, h.project_id, h.repository_id, h.connection_id)
          WHERE h.id = receiver AND public.app_receiver(receiver) IS NOT NULL
            AND (x.organization_id, x.project_id, x.workflow_id) = (w.organization_id, w.project_id, w.id)
            AND x.provider_run_id = github_run AND (x.provider_attempt IS NULL OR attempt >= x.provider_attempt)
            AND (x.next_poll_at IS NOT NULL OR attempt > COALESCE(x.provider_attempt, 0))
            AND (x.next_poll_at IS NULL OR x.next_poll_at <= now() + interval '30 seconds')
        $$;
        REVOKE ALL ON FUNCTION public.github_wake_run(uuid, bigint, integer) FROM PUBLIC;
        GRANT EXECUTE ON FUNCTION public.github_wake_run(uuid, bigint, integer) TO devsecops_app;
    """)


def downgrade():
    op.execute("DROP FUNCTION public.github_wake_run(uuid, bigint, integer)")
    op.execute("DROP FUNCTION public.github_execution_source(uuid, boolean)")
    op.drop_table("github_executions")
    op.drop_table("github_workflow_revisions")
    op.drop_constraint("repository_execution_provider", "repository_connections", type_="check")
    op.drop_column("repository_connections", "execution_provider")
