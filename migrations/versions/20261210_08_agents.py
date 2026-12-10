"""Add the scoped Phase 5 investigation ledger and vector evidence store."""

from alembic import op

revision = "20261210_08"
down_revision = "20261210_07"
branch_labels = None
depends_on = None

PROJECT_TABLES = ("ai_investigations", "ai_tasks", "ai_events", "ai_evidence", "ai_documents", "ai_conversations")
AI_TABLES = ("ai_settings", *PROJECT_TABLES)


def upgrade():
    op.execute("CREATE EXTENSION IF NOT EXISTS vector")
    op.execute("""
        DO $$ BEGIN
            IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'devsecops_ai') THEN
                CREATE ROLE devsecops_ai NOLOGIN;
            END IF;
        END $$;
        CREATE TABLE ai_settings (
            organization_id uuid PRIMARY KEY REFERENCES organizations(id),
            actor_id uuid NOT NULL REFERENCES users(id),
            revision integer NOT NULL,
            profile jsonb NOT NULL,
            credential jsonb,
            automatic_since timestamptz,
            health jsonb NOT NULL
        );
        CREATE TABLE ai_conversations (
            id uuid PRIMARY KEY,
            organization_id uuid NOT NULL,
            project_id uuid NOT NULL,
            owner_id uuid NOT NULL REFERENCES users(id),
            run_id uuid,
            created_at timestamptz NOT NULL DEFAULT now(),
            UNIQUE (organization_id, project_id, id),
            FOREIGN KEY (organization_id, project_id) REFERENCES projects(organization_id, id),
            FOREIGN KEY (organization_id, project_id, run_id) REFERENCES pipeline_runs(organization_id, project_id, id)
        );
        CREATE TABLE ai_investigations (
            id uuid PRIMARY KEY,
            organization_id uuid NOT NULL,
            project_id uuid NOT NULL,
            actor_id uuid NOT NULL REFERENCES users(id),
            run_id uuid,
            finding_id uuid,
            conversation_id uuid,
            request_key varchar(160) NOT NULL,
            trigger varchar(40) NOT NULL,
            input jsonb NOT NULL,
            state varchar(24) NOT NULL,
            provider_revision integer,
            model jsonb NOT NULL,
            result jsonb,
            error varchar(64),
            usage jsonb NOT NULL,
            fence uuid,
            lease_until timestamptz,
            attempts integer NOT NULL,
            started_at timestamptz,
            completed_at timestamptz,
            created_at timestamptz NOT NULL DEFAULT now(),
            UNIQUE (organization_id, project_id, id),
            UNIQUE (organization_id, project_id, request_key),
            FOREIGN KEY (organization_id, project_id) REFERENCES projects(organization_id, id),
            FOREIGN KEY (organization_id, project_id, run_id) REFERENCES pipeline_runs(organization_id, project_id, id),
            FOREIGN KEY (organization_id, project_id, finding_id) REFERENCES security_findings(organization_id, project_id, id),
            FOREIGN KEY (organization_id, project_id, conversation_id) REFERENCES ai_conversations(organization_id, project_id, id)
        );
        CREATE INDEX ai_claim_idx ON ai_investigations (state, lease_until, created_at);
        CREATE INDEX ai_project_activity_idx ON ai_investigations (organization_id, project_id, created_at);
        CREATE TABLE ai_tasks (
            id uuid PRIMARY KEY,
            organization_id uuid NOT NULL,
            project_id uuid NOT NULL,
            investigation_id uuid NOT NULL,
            agent varchar(24) NOT NULL,
            state varchar(24) NOT NULL,
            dependencies jsonb NOT NULL,
            result jsonb,
            error varchar(64),
            usage jsonb NOT NULL,
            started_at timestamptz,
            completed_at timestamptz,
            UNIQUE (investigation_id, agent),
            FOREIGN KEY (organization_id, project_id, investigation_id)
                REFERENCES ai_investigations(organization_id, project_id, id) ON DELETE CASCADE
        );
        CREATE TABLE ai_events (
            id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
            organization_id uuid NOT NULL,
            project_id uuid NOT NULL,
            investigation_id uuid,
            actor_id uuid NOT NULL REFERENCES users(id),
            kind varchar(32) NOT NULL,
            agent varchar(24),
            payload jsonb NOT NULL,
            created_at timestamptz NOT NULL DEFAULT now(),
            FOREIGN KEY (organization_id, project_id) REFERENCES projects(organization_id, id),
            FOREIGN KEY (organization_id, project_id, investigation_id)
                REFERENCES ai_investigations(organization_id, project_id, id) ON DELETE CASCADE
        );
        CREATE INDEX ai_event_replay_idx ON ai_events (investigation_id, id);
        CREATE TABLE ai_evidence (
            id uuid PRIMARY KEY,
            organization_id uuid NOT NULL,
            project_id uuid NOT NULL,
            investigation_id uuid NOT NULL,
            tool varchar(44) NOT NULL,
            source jsonb NOT NULL,
            facts jsonb NOT NULL,
            FOREIGN KEY (organization_id, project_id, investigation_id)
                REFERENCES ai_investigations(organization_id, project_id, id) ON DELETE CASCADE
        );
        CREATE INDEX ai_evidence_investigation_idx ON ai_evidence (investigation_id);
        CREATE TABLE ai_documents (
            id uuid PRIMARY KEY,
            organization_id uuid NOT NULL,
            project_id uuid NOT NULL,
            collection varchar(32) NOT NULL,
            origin varchar(170) NOT NULL,
            revision varchar(80) NOT NULL,
            chunk integer NOT NULL,
            content text NOT NULL,
            source jsonb NOT NULL,
            embedding vector(384),
            embedding_model varchar(80),
            expires_at timestamptz NOT NULL,
            created_at timestamptz NOT NULL DEFAULT now(),
            UNIQUE (organization_id, project_id, collection, origin, revision, chunk),
            FOREIGN KEY (organization_id, project_id) REFERENCES projects(organization_id, id)
        );
        CREATE INDEX ai_document_scope_idx ON ai_documents (organization_id, project_id, collection, expires_at);
        CREATE INDEX ai_document_vector_idx ON ai_documents USING hnsw (embedding vector_cosine_ops);
        CREATE INDEX ai_document_keyword_idx ON ai_documents USING gin (to_tsvector('simple', content));
    """)
    for table in AI_TABLES:
        scope = "organization_id = public.app_organization() AND public.app_role(organization_id) IS NOT NULL"
        if table != "ai_settings":
            scope += " AND public.app_project_visible(organization_id, project_id)"
        edit = scope + " AND public.app_role(organization_id) IN ('owner', 'administrator', 'developer')"
        if table in {"ai_settings", "ai_documents"}:
            edit = scope + " AND public.app_role(organization_id) IN ('owner', 'administrator')"
        if table == "ai_conversations":
            scope += " AND owner_id = public.app_actor()"
            edit += " AND owner_id = public.app_actor()"
        if table == "ai_investigations":
            convo = " AND (conversation_id IS NULL OR actor_id = public.app_actor())"
            scope += convo
            edit += convo
        if table in {"ai_tasks", "ai_events", "ai_evidence"}:
            scope += f" AND EXISTS (SELECT 1 FROM ai_investigations i WHERE i.id = {table}.investigation_id)"
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
        op.execute(f"CREATE POLICY ai_browser_read ON {table} FOR SELECT TO devsecops_app USING ({scope})")
        op.execute(f"CREATE POLICY ai_worker_access ON {table} TO devsecops_ai USING (true) WITH CHECK (true)")
        op.execute(f"GRANT SELECT, INSERT, UPDATE, DELETE ON {table} TO devsecops_ai")
        op.execute(f"GRANT SELECT ON {table} TO devsecops_app")
        if table in {"ai_settings", "ai_investigations", "ai_documents", "ai_conversations"}:
            op.execute(f"GRANT INSERT ON {table} TO devsecops_app")
            op.execute(f"CREATE POLICY ai_browser_insert ON {table} FOR INSERT TO devsecops_app WITH CHECK ({edit})")
        if table in {"ai_settings", "ai_investigations", "ai_documents"}:
            columns = {"ai_settings": "actor_id, revision, profile, credential, automatic_since, health",
                       "ai_investigations": "state, completed_at", "ai_documents": "expires_at"}[table]
            op.execute(f"GRANT UPDATE ({columns}) ON {table} TO devsecops_app")
            op.execute(f"CREATE POLICY ai_browser_update ON {table} FOR UPDATE TO devsecops_app USING ({edit}) WITH CHECK ({edit})")
    op.execute("GRANT DELETE ON ai_documents TO devsecops_app")
    op.execute("CREATE POLICY ai_document_delete ON ai_documents FOR DELETE TO devsecops_app USING ("
               "organization_id = public.app_organization() AND public.app_project_visible(organization_id, project_id) "
               "AND public.app_role(organization_id) IN ('owner', 'administrator'))")
    op.execute("GRANT INSERT ON ai_events TO devsecops_app")
    op.execute("CREATE POLICY ai_mcp_audit ON ai_events FOR INSERT TO devsecops_app WITH CHECK ("
               "investigation_id IS NULL AND actor_id = public.app_actor() AND organization_id = public.app_organization() "
               "AND public.app_project_visible(organization_id, project_id))")
    op.execute("GRANT USAGE ON SEQUENCE ai_events_id_seq TO devsecops_app, devsecops_ai")


def downgrade():
    for table in reversed(AI_TABLES):
        op.drop_table(table)
