"""Record successful versioned variable deliveries without storing their values."""

from alembic import op

from devsecops.pipelines.github_models import GitHubVariableSync

revision = "20261210_14"
down_revision = "20261210_13"
branch_labels = None
depends_on = None


def upgrade():
    GitHubVariableSync.__table__.create(op.get_bind())
    scope = "organization_id = public.app_organization() AND public.app_project_visible(organization_id, project_id)"
    op.execute("ALTER TABLE github_variable_synchronizations ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE github_variable_synchronizations FORCE ROW LEVEL SECURITY")
    op.execute("GRANT SELECT, INSERT ON github_variable_synchronizations TO devsecops_app")
    op.execute(f"CREATE POLICY github_sync_read ON github_variable_synchronizations FOR SELECT TO devsecops_app USING ({scope})")
    op.execute(f"CREATE POLICY github_sync_insert ON github_variable_synchronizations FOR INSERT TO devsecops_app "
               f"WITH CHECK ({scope} AND public.app_role(organization_id) IN ('owner','administrator'))")


def downgrade():
    op.drop_table("github_variable_synchronizations")
