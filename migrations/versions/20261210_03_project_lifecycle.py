"""Reversible project archival and webhook intake guard."""

import sqlalchemy as sa
from alembic import op

revision = "20261210_03"
down_revision = "20261210_02"
branch_labels = None
depends_on = None


def receiver_function(archive_predicate: str) -> None:
    op.execute(f"""
        CREATE OR REPLACE FUNCTION public.app_receiver(receiver uuid) RETURNS jsonb
        LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog AS $$
            SELECT jsonb_build_object(
                'organization_id', h.organization_id, 'project_id', h.project_id,
                'provider', h.provider, 'external_repository_id', h.external_repository_id,
                'encrypted_secret', h.encrypted_secret
            )
            FROM public.repository_webhooks h
            JOIN public.provider_connections c ON c.id = h.connection_id AND c.organization_id = h.organization_id
            JOIN public.projects p ON p.id = h.project_id AND p.organization_id = h.organization_id
            JOIN public.repository_connections r ON r.id = h.repository_id AND r.connection_id = c.id
                AND r.external_id = h.external_repository_id
            WHERE h.id = receiver AND h.revoked_at IS NULL AND h.encrypted_secret IS NOT NULL
                AND c.revoked_at IS NULL {archive_predicate}
        $$;
    """)


def upgrade():
    op.add_column("projects", sa.Column("archived_at", sa.DateTime(timezone=True), nullable=True))
    op.execute("GRANT UPDATE (archived_at) ON public.projects TO devsecops_app")
    receiver_function("AND p.archived_at IS NULL")


def downgrade():
    receiver_function("")
    op.execute("REVOKE UPDATE (archived_at) ON public.projects FROM devsecops_app")
    op.drop_column("projects", "archived_at")
