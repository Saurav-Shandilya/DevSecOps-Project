"""Add the delivery queue, target records and independent decisions."""

from alembic import op

from devsecops.deployments.models import Approval, Deployment, Event, Target

revision = "20261210_11"
down_revision = "20261210_10"
branch_labels = None
depends_on = None
MODELS = (Target, Deployment, Approval, Event)


def upgrade():
    scope = "organization_id = public.app_organization() AND public.app_project_visible(organization_id, project_id)"
    edit = f"{scope} AND public.app_role(organization_id) IN ('owner', 'administrator', 'developer')"
    manage = f"{scope} AND public.app_role(organization_id) IN ('owner', 'administrator')"
    for model in MODELS:
        table = model.__tablename__
        model.__table__.create(op.get_bind())
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
        op.execute(f"GRANT SELECT, INSERT ON {table} TO devsecops_app")
        op.execute(f"CREATE POLICY delivery_read ON {table} FOR SELECT TO devsecops_app USING ({scope})")
        op.execute(f"CREATE POLICY delivery_insert ON {table} FOR INSERT TO devsecops_app "
                   f"WITH CHECK ({manage if model in (Target, Approval) else edit})")
        op.execute(f"GRANT SELECT ON {table} TO devsecops_executor")
        op.execute(f"CREATE POLICY delivery_broker_read ON {table} FOR SELECT TO devsecops_executor USING (true)")
    op.execute("GRANT UPDATE (state, reason, sequence, completed_at) ON delivery_deployments TO devsecops_app")
    op.execute(f"CREATE POLICY delivery_update ON delivery_deployments FOR UPDATE TO devsecops_app "
               f"USING ({edit}) WITH CHECK ({edit})")
    op.execute("GRANT UPDATE (state, reason, sequence, lease_digest, lease_until, started_at, completed_at) "
               "ON delivery_deployments TO devsecops_executor")
    op.execute("CREATE POLICY delivery_broker_update ON delivery_deployments FOR UPDATE TO devsecops_executor "
               "USING (true) WITH CHECK (true)")
    op.execute("GRANT INSERT ON delivery_events TO devsecops_executor")
    op.execute("CREATE POLICY delivery_broker_events ON delivery_events FOR INSERT TO devsecops_executor WITH CHECK (true)")


def downgrade():
    for model in reversed(MODELS):
        op.drop_table(model.__tablename__)
