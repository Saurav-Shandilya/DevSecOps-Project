"""Add a workspace provider catalog and project data-sharing decisions."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

from devsecops.agents.models import ModelProvider, ProjectSharing

revision = "20261210_13"
down_revision = "20261210_12"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("DROP INDEX ai_document_vector_idx")
    op.execute("ALTER TABLE ai_documents ALTER COLUMN embedding TYPE vector")
    op.add_column("ai_settings", sa.Column("routing", JSONB, server_default="{}", nullable=False))
    op.execute("GRANT UPDATE (routing) ON ai_settings TO devsecops_app")
    for model in (ModelProvider, ProjectSharing):
        model.__table__.create(op.get_bind())
        table = model.__tablename__
        scope = "organization_id = public.app_organization() AND public.app_role(organization_id) IS NOT NULL"
        if model is ProjectSharing:
            scope += " AND public.app_project_visible(organization_id, project_id)"
        else:
            scope += " AND public.app_role(organization_id) IN ('owner', 'administrator')"
        edit = f"{scope} AND public.app_role(organization_id) IN ('owner', 'administrator')"
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
        op.execute(f"GRANT SELECT, INSERT, UPDATE, DELETE ON {table} TO devsecops_app")
        op.execute(f"CREATE POLICY byo_read ON {table} FOR SELECT TO devsecops_app USING ({scope})")
        op.execute(f"CREATE POLICY byo_write ON {table} FOR ALL TO devsecops_app USING ({edit}) WITH CHECK ({edit})")
        op.execute(f"GRANT SELECT ON {table} TO devsecops_ai")
        op.execute(f"CREATE POLICY byo_worker ON {table} FOR SELECT TO devsecops_ai USING (true)")


def downgrade():
    op.execute("UPDATE ai_documents SET embedding = NULL, embedding_model = NULL "
               "WHERE embedding IS NOT NULL AND vector_dims(embedding) <> 384")
    op.execute("ALTER TABLE ai_documents ALTER COLUMN embedding TYPE vector(384)")
    op.execute("CREATE INDEX ai_document_vector_idx ON ai_documents USING hnsw (embedding vector_cosine_ops)")
    op.drop_table("ai_project_sharing")
    op.drop_table("ai_model_providers")
    op.drop_column("ai_settings", "routing")
