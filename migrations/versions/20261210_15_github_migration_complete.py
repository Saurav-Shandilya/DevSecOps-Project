"""Complete GitHub Actions webhooks, auto-enrollment, OIDC deployment authorization and variable sync."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

from devsecops.deployments.models import DeploymentAuthorization
from devsecops.repositories.models import GitHubAppDelivery

revision = "20261210_15"
down_revision = "20261210_14"
branch_labels = None
depends_on = None


def _add_column_if_missing(table: str, column: sa.Column) -> None:
    existing = {col["name"] for col in sa.inspect(op.get_bind()).get_columns(table)}
    if column.name not in existing:
        op.add_column(table, column)


def upgrade():
    _add_column_if_missing("provider_connections", sa.Column("webhook_secret", postgresql.JSONB(none_as_null=True), nullable=True))
    _add_column_if_missing("provider_connections", sa.Column("installation_meta", postgresql.JSONB(), server_default="{}", nullable=False))
    op.execute("GRANT UPDATE (webhook_secret, installation_meta) ON provider_connections TO devsecops_app")

    _add_column_if_missing("github_executions", sa.Column("last_event_at", sa.DateTime(timezone=True), nullable=True))
    _add_column_if_missing("github_executions", sa.Column("rate_limited_until", sa.DateTime(timezone=True), nullable=True))
    op.execute("GRANT UPDATE (last_event_at, rate_limited_until) ON github_executions TO devsecops_app")

    _add_column_if_missing("github_variable_synchronizations", sa.Column("remote_deleted_at", sa.DateTime(timezone=True), nullable=True))
    scope = "organization_id = public.app_organization() AND public.app_project_visible(organization_id, project_id)"
    op.execute("GRANT UPDATE (remote_deleted_at) ON github_variable_synchronizations TO devsecops_app")
    op.execute(f"CREATE POLICY github_sync_update ON github_variable_synchronizations FOR UPDATE TO devsecops_app "
               f"USING ({scope} AND public.app_role(organization_id) IN ('owner','administrator')) "
               f"WITH CHECK ({scope} AND public.app_role(organization_id) IN ('owner','administrator'))")

    GitHubAppDelivery.__table__.create(op.get_bind())
    op.execute("ALTER TABLE github_app_deliveries ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE github_app_deliveries FORCE ROW LEVEL SECURITY")
    op.execute("GRANT SELECT ON github_app_deliveries TO devsecops_app")
    op.execute("CREATE POLICY app_delivery_read ON github_app_deliveries FOR SELECT TO devsecops_app "
               "USING (organization_id = public.app_organization() AND public.app_role(organization_id) IS NOT NULL)")

    DeploymentAuthorization.__table__.create(op.get_bind())
    op.execute("ALTER TABLE delivery_authorizations ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE delivery_authorizations FORCE ROW LEVEL SECURITY")
    edit = f"{scope} AND public.app_role(organization_id) IN ('owner', 'administrator', 'developer')"
    op.execute("GRANT SELECT, INSERT ON delivery_authorizations TO devsecops_app")
    op.execute("GRANT UPDATE (used_at) ON delivery_authorizations TO devsecops_app")
    op.execute("GRANT UPDATE (started_at) ON delivery_deployments TO devsecops_app")
    op.execute(f"CREATE POLICY auth_read ON delivery_authorizations FOR SELECT TO devsecops_app USING ({scope})")
    op.execute(f"CREATE POLICY auth_insert ON delivery_authorizations FOR INSERT TO devsecops_app WITH CHECK ({edit})")
    op.execute(f"CREATE POLICY auth_update ON delivery_authorizations FOR UPDATE TO devsecops_app USING ({edit}) WITH CHECK ({edit})")
    op.execute("GRANT SELECT, UPDATE ON delivery_authorizations TO devsecops_executor")
    op.execute("CREATE POLICY auth_broker_read ON delivery_authorizations FOR SELECT TO devsecops_executor USING (true)")
    op.execute("CREATE POLICY auth_broker_update ON delivery_authorizations FOR UPDATE TO devsecops_executor USING (true) WITH CHECK (true)")

    op.execute("""
        CREATE FUNCTION public.app_connection_webhook(conn uuid) RETURNS jsonb
        LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog AS $$
          SELECT jsonb_build_object(
            'organization_id', c.organization_id,
            'provider', c.provider,
            'webhook_secret', c.webhook_secret,
            'installation_meta', c.installation_meta
          )
          FROM public.provider_connections c
          WHERE c.id = conn AND c.revoked_at IS NULL AND c.webhook_secret IS NOT NULL
        $$;

        CREATE FUNCTION public.app_record_app_delivery(
          conn uuid, event_id text, event_digest text, event_type text,
          ext_repo_id text, event_ref text, commit_id text, event_action text
        ) RETURNS boolean
        LANGUAGE sql SECURITY DEFINER SET search_path = pg_catalog AS $$
          WITH inserted AS (
            INSERT INTO public.github_app_deliveries (
              id, organization_id, connection_id, delivery_id, body_digest, event,
              external_repository_id, ref, commit_sha, action
            )
            SELECT gen_random_uuid(), c.organization_id, c.id, event_id, event_digest, event_type,
                   ext_repo_id, event_ref, commit_id, event_action
            FROM public.provider_connections c
            WHERE c.id = conn AND c.revoked_at IS NULL
            ON CONFLICT DO NOTHING
            RETURNING id
          )
          SELECT EXISTS (SELECT 1 FROM inserted)
        $$;

        CREATE FUNCTION public.app_update_installation_meta(conn uuid, meta jsonb) RETURNS void
        LANGUAGE sql SECURITY DEFINER SET search_path = pg_catalog AS $$
          UPDATE public.provider_connections
          SET installation_meta = COALESCE(installation_meta, '{}'::jsonb) || meta
          WHERE id = conn AND revoked_at IS NULL
        $$;

        CREATE FUNCTION public.github_enroll_remote_run(
          conn uuid, ext_repo_id text, branch_name text, commit_id text, trig text,
          github_run_id bigint, github_attempt integer, workflow_blob text,
          display_title text, event_at timestamptz
        ) RETURNS jsonb
        LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog AS $$
        DECLARE
          v_existing record;
          v_repo record;
          v_workflow record;
          v_config record;
          v_policy record;
          v_version record;
          v_run_id uuid;
          v_title_uuid uuid;
          v_stage jsonb;
          v_source jsonb;
          v_policy_json jsonb;
          v_dispatch_pending record;
        BEGIN
          IF github_run_id IS NOT NULL THEN
            SELECT x.run_id, x.provider_attempt, x.last_event_at INTO v_existing
            FROM public.github_executions x
            JOIN public.github_workflow_revisions w ON (w.organization_id, w.project_id, w.id)
               = (x.organization_id, x.project_id, x.workflow_id)
            WHERE w.external_repository_id = ext_repo_id
              AND (conn IS NULL OR w.connection_id = conn)
              AND x.provider_run_id = github_run_id
            LIMIT 1;
            IF FOUND THEN
              IF (event_at IS NOT NULL AND v_existing.last_event_at IS NOT NULL AND event_at < v_existing.last_event_at)
                 OR (github_attempt IS NOT NULL AND v_existing.provider_attempt IS NOT NULL AND github_attempt < v_existing.provider_attempt) THEN
                RETURN jsonb_build_object('status', 'stale', 'run_id', v_existing.run_id);
              END IF;
              UPDATE public.github_executions
              SET next_poll_at = now(),
                  last_event_at = COALESCE(GREATEST(last_event_at, event_at), event_at, last_event_at)
              WHERE run_id = v_existing.run_id;
              RETURN jsonb_build_object('status', 'woken', 'run_id', v_existing.run_id);
            END IF;

            IF display_title IS NOT NULL AND display_title LIKE 'DevSecOps %' THEN
              BEGIN
                v_title_uuid := substring(display_title from 11)::uuid;
                UPDATE public.github_executions x
                SET provider_run_id = github_run_id,
                    provider_attempt = COALESCE(github_attempt, 1),
                    next_poll_at = now(),
                    last_event_at = COALESCE(event_at, now())
                FROM public.github_workflow_revisions w
                WHERE x.run_id = v_title_uuid
                  AND (w.organization_id, w.project_id, w.id) = (x.organization_id, x.project_id, x.workflow_id)
                  AND w.external_repository_id = ext_repo_id
                  AND x.provider_run_id IS NULL;
                IF FOUND THEN
                  RETURN jsonb_build_object('status', 'bound', 'run_id', v_title_uuid);
                END IF;
              EXCEPTION WHEN invalid_text_representation THEN
                NULL;
              END;
            END IF;
          END IF;

          SELECT r.*, p.archived_at, c.revoked_at AS conn_revoked
          INTO v_repo
          FROM public.repository_connections r
          JOIN public.projects p ON (p.organization_id, p.id) = (r.organization_id, r.project_id)
          JOIN public.provider_connections c ON (c.organization_id, c.id) = (r.organization_id, r.connection_id)
          WHERE r.provider = 'github'
            AND r.external_id = ext_repo_id
            AND (conn IS NULL OR r.connection_id = conn)
            AND r.execution_provider = 'github-actions'
            AND r.branch = branch_name
            AND p.archived_at IS NULL
            AND c.revoked_at IS NULL
          ORDER BY r.created_at DESC
          LIMIT 1;
          IF NOT FOUND THEN
            RETURN jsonb_build_object('status', 'unmatched');
          END IF;

          SELECT w.* INTO v_workflow
          FROM public.github_workflow_revisions w
          WHERE w.organization_id = v_repo.organization_id
            AND w.project_id = v_repo.project_id
            AND w.repository_id = v_repo.id
            AND w.branch = branch_name
            AND w.sync_result->>'status' <> 'review'
            AND (workflow_blob IS NULL OR w.blob = workflow_blob)
          ORDER BY w.created_at DESC
          LIMIT 1;
          IF NOT FOUND THEN
            RETURN jsonb_build_object('status', 'workflow_unrecognized');
          END IF;

          IF github_run_id IS NOT NULL THEN
            SELECT x.run_id INTO v_dispatch_pending
            FROM public.github_executions x
            JOIN public.pipeline_runs r ON r.id = x.run_id
            WHERE x.organization_id = v_repo.organization_id
              AND x.project_id = v_repo.project_id
              AND x.provider_run_id IS NULL
              AND r.source->>'commit_sha' = commit_id
              AND r.trigger IN ('push', 'pull_request')
              AND r.status IN ('queued', 'preparing')
            ORDER BY r.created_at DESC
            LIMIT 1;
            IF FOUND THEN
              UPDATE public.github_executions
              SET provider_run_id = github_run_id,
                  provider_attempt = COALESCE(github_attempt, 1),
                  next_poll_at = now(),
                  last_event_at = COALESCE(event_at, now())
              WHERE run_id = v_dispatch_pending.run_id;
              RETURN jsonb_build_object('status', 'bound', 'run_id', v_dispatch_pending.run_id);
            END IF;
          ELSE
            SELECT x.run_id INTO v_dispatch_pending
            FROM public.github_executions x
            JOIN public.pipeline_runs r ON r.id = x.run_id
            WHERE x.organization_id = v_repo.organization_id
              AND x.project_id = v_repo.project_id
              AND r.source->>'commit_sha' = commit_id
              AND r.trigger = trig
              AND r.created_at > now() - interval '2 minutes'
            ORDER BY r.created_at DESC
            LIMIT 1;
            IF FOUND THEN
              RETURN jsonb_build_object('status', 'duplicate', 'run_id', v_dispatch_pending.run_id);
            END IF;
          END IF;

          SELECT v.* INTO v_version
          FROM public.pipeline_versions v
          WHERE v.organization_id = v_repo.organization_id
            AND v.project_id = v_repo.project_id
            AND v.id = v_workflow.pipeline_version_id;
          IF NOT FOUND THEN
            RETURN jsonb_build_object('status', 'version_missing');
          END IF;

          SELECT cv.* INTO v_config
          FROM public.configuration_versions cv
          JOIN public.project_environments pe ON (pe.organization_id, pe.project_id, pe.id)
             = (cv.organization_id, cv.project_id, cv.environment_id)
          WHERE cv.organization_id = v_repo.organization_id
            AND cv.project_id = v_repo.project_id
          ORDER BY (pe.name = 'testing') DESC, cv.created_at DESC
          LIMIT 1;
          IF NOT FOUND THEN
            RETURN jsonb_build_object('status', 'configuration_missing');
          END IF;

          SELECT ep.* INTO v_policy
          FROM public.execution_policies ep
          WHERE ep.organization_id = v_repo.organization_id
            AND ep.project_id = v_repo.project_id
          ORDER BY ep.number DESC
          LIMIT 1;

          v_run_id := gen_random_uuid();
          v_policy_json := COALESCE(v_policy.rules, v_workflow.policy);
          v_source := jsonb_build_object(
            'provider', 'github',
            'repository', v_repo.full_name,
            'branch', branch_name,
            'commit_sha', commit_id,
            'environment', COALESCE(v_config.snapshot->>'environment', 'testing'),
            'repository_id', v_repo.id::text,
            'external_repository_id', v_repo.external_id,
            'variable_versions', COALESCE(v_config.snapshot->'variable_versions', '[]'::jsonb),
            'connection_id', v_repo.connection_id::text,
            'execution_provider', 'github-actions'
          );

          INSERT INTO public.pipeline_runs (
            id, organization_id, project_id, pipeline_version_id, configuration_id, environment_id,
            policy_id, policy, source, status, trigger, requested_by, request_key, request_digest, next_sequence
          ) VALUES (
            v_run_id, v_repo.organization_id, v_repo.project_id, v_version.id, v_config.id, v_config.environment_id,
            v_policy.id, v_policy_json, v_source,
            CASE WHEN github_run_id IS NOT NULL THEN 'preparing' ELSE 'queued' END,
            trig, v_workflow.created_by,
            CASE WHEN github_run_id IS NOT NULL THEN 'ghrun:' || github_run_id::text
                 ELSE 'ghhook:' || trig || ':' || commit_id || ':' || v_run_id::text END,
            md5(v_run_id::text),
            2
          );

          FOR v_stage IN SELECT jsonb_array_elements(v_version.graph->'stages')
          LOOP
            INSERT INTO public.stage_runs (
              id, organization_id, project_id, run_id, key, status, attempt_count
            ) VALUES (
              gen_random_uuid(), v_repo.organization_id, v_repo.project_id, v_run_id,
              v_stage->>'id',
              CASE WHEN v_workflow.unavailable ? (v_stage->>'id') THEN 'skipped' ELSE 'pending' END,
              0
            );
          END LOOP;

          INSERT INTO public.github_executions (
            run_id, organization_id, project_id, workflow_id, provider_run_id, provider_attempt,
            next_poll_at, dispatch_started_at, last_event_at, failures, jobs, evidence
          ) VALUES (
            v_run_id, v_repo.organization_id, v_repo.project_id, v_workflow.id,
            github_run_id, COALESCE(github_attempt, CASE WHEN github_run_id IS NOT NULL THEN 1 ELSE NULL END),
            now(), now(), COALESCE(event_at, now()), 0, '{}'::jsonb, '{}'::jsonb
          );

          INSERT INTO public.execution_events (
            organization_id, project_id, run_id, sequence, kind, data
          ) VALUES
          (v_repo.organization_id, v_repo.project_id, v_run_id, 0, 'run.created',
           jsonb_build_object('trigger', trig, 'commit', commit_id, 'enrolled_externally', true)),
          (v_repo.organization_id, v_repo.project_id, v_run_id, 1, 'github.enrolled',
           jsonb_build_object('workflow_id', v_workflow.id::text, 'provider_run_id', github_run_id));

          RETURN jsonb_build_object('status', 'enrolled', 'run_id', v_run_id);
        END;
        $$;

        CREATE FUNCTION public.github_active_projects_for_poll() RETURNS SETOF jsonb
        LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog AS $$
          SELECT DISTINCT ON (r.id) jsonb_build_object(
            'organization_id', r.organization_id,
            'project_id', r.project_id,
            'repository_id', r.id,
            'connection_id', r.connection_id,
            'external_id', r.external_id,
            'full_name', r.full_name,
            'branch', r.branch,
            'credential', c.credential,
            'workflow_id', w.id,
            'blob', w.blob
          )
          FROM public.repository_connections r
          JOIN public.projects p ON (p.organization_id, p.id) = (r.organization_id, r.project_id)
          JOIN public.provider_connections c ON (c.organization_id, c.id) = (r.organization_id, r.connection_id)
          JOIN public.github_workflow_revisions w ON (w.organization_id, w.project_id, w.repository_id)
             = (r.organization_id, r.project_id, r.id)
          WHERE r.provider = 'github'
            AND r.execution_provider = 'github-actions'
            AND p.archived_at IS NULL
            AND c.revoked_at IS NULL
            AND c.credential IS NOT NULL
            AND w.sync_result->>'status' <> 'review'
          ORDER BY r.id, w.created_at DESC
          LIMIT 20
        $$;

        CREATE FUNCTION public.github_deployment_lookup(
          p_org uuid, p_proj uuid, p_targ uuid, p_env text, p_sha text, p_run_id bigint, p_attempt integer
        ) RETURNS jsonb
        LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog AS $$
          SELECT jsonb_build_object(
            'deployment_id', d.id,
            'actor_id', d.requested_by,
            'organization_id', d.organization_id,
            'project_id', d.project_id,
            'workflow_id', x.workflow_id,
            'workflow_blob', w.blob,
            'repository_id', r.id,
            'external_repository_id', r.external_id,
            'repository_name', r.full_name,
            'run_id', x.run_id
          )
          FROM public.delivery_deployments d
          JOIN public.delivery_releases rel ON (rel.organization_id, rel.project_id, rel.id)
             = (d.organization_id, d.project_id, d.release_id)
          JOIN public.github_executions x ON (x.organization_id, x.project_id, x.run_id)
             = (rel.organization_id, rel.project_id, rel.run_id)
          JOIN public.github_workflow_revisions w ON (w.organization_id, w.project_id, w.id)
             = (x.organization_id, x.project_id, x.workflow_id)
          JOIN public.repository_connections r ON (r.organization_id, r.project_id, r.id)
             = (w.organization_id, w.project_id, w.repository_id)
          WHERE d.organization_id = p_org
            AND d.project_id = p_proj
            AND d.target_id = p_targ
            AND d.binding->>'environment' = p_env
            AND rel.provenance->>'commit_sha' = p_sha
            AND x.provider_run_id = p_run_id
            AND COALESCE(x.provider_attempt, 1) = p_attempt
            AND d.state = 'queued'
            AND d.expires_at > now()
          LIMIT 1
        $$;

        CREATE FUNCTION public.github_deployment_lease_lookup(dep_id uuid, digest text) RETURNS jsonb
        LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog AS $$
          SELECT jsonb_build_object(
            'authorization_id', a.id,
            'organization_id', a.organization_id,
            'project_id', a.project_id,
            'deployment_id', a.deployment_id,
            'actor_id', d.requested_by
          )
          FROM public.delivery_authorizations a
          JOIN public.delivery_deployments d ON (d.organization_id, d.project_id, d.id)
             = (a.organization_id, a.project_id, a.deployment_id)
          WHERE a.deployment_id = dep_id
            AND a.lease_digest = digest
            AND a.used_at IS NULL
            AND a.expires_at > now()
          LIMIT 1
        $$;

        REVOKE ALL ON FUNCTION
          public.app_connection_webhook(uuid),
          public.app_record_app_delivery(uuid, text, text, text, text, text, text, text),
          public.app_update_installation_meta(uuid, jsonb),
          public.github_enroll_remote_run(uuid, text, text, text, text, bigint, integer, text, text, timestamptz),
          public.github_active_projects_for_poll(),
          public.github_deployment_lookup(uuid, uuid, uuid, text, text, bigint, integer),
          public.github_deployment_lease_lookup(uuid, text)
        FROM PUBLIC;

        GRANT EXECUTE ON FUNCTION
          public.app_connection_webhook(uuid),
          public.app_record_app_delivery(uuid, text, text, text, text, text, text, text),
          public.app_update_installation_meta(uuid, jsonb),
          public.github_enroll_remote_run(uuid, text, text, text, text, bigint, integer, text, text, timestamptz),
          public.github_deployment_lookup(uuid, uuid, uuid, text, text, bigint, integer),
          public.github_deployment_lease_lookup(uuid, text)
        TO devsecops_app;

        GRANT EXECUTE ON FUNCTION
          public.github_enroll_remote_run(uuid, text, text, text, text, bigint, integer, text, text, timestamptz),
          public.github_active_projects_for_poll()
        TO devsecops_executor;
    """)


def downgrade():
    op.execute("""
        DROP FUNCTION IF EXISTS public.github_deployment_lease_lookup(uuid, text);
        DROP FUNCTION IF EXISTS public.github_deployment_lookup(uuid, uuid, uuid, text, text, bigint, integer);
        DROP FUNCTION IF EXISTS public.github_active_projects_for_poll();
        DROP FUNCTION IF EXISTS public.github_enroll_remote_run(uuid, text, text, text, text, bigint, integer, text, text, timestamptz);
        DROP FUNCTION IF EXISTS public.app_update_installation_meta(uuid, jsonb);
        DROP FUNCTION IF EXISTS public.app_record_app_delivery(uuid, text, text, text, text, text, text, text);
        DROP FUNCTION IF EXISTS public.app_connection_webhook(uuid);
    """)
    op.execute("REVOKE UPDATE (started_at) ON delivery_deployments FROM devsecops_app")
    op.drop_table("delivery_authorizations")
    op.drop_table("github_app_deliveries")
    op.execute("DROP POLICY IF EXISTS github_sync_update ON github_variable_synchronizations")
    op.drop_column("github_variable_synchronizations", "remote_deleted_at")
    op.drop_column("github_executions", "rate_limited_until")
    op.drop_column("github_executions", "last_event_at")
    op.drop_column("provider_connections", "installation_meta")
    op.drop_column("provider_connections", "webhook_secret")
