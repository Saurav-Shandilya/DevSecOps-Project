"""Add the project-scoped Level 2 remediation ledger."""

from alembic import op

from devsecops.remediation.models import (
    Approval,
    Attempt,
    Decision,
    Event,
    FindingReview,
    Patch,
    Policy,
    Proposal,
)

revision = "20261210_09"
down_revision = "20261210_08"
branch_labels = None
depends_on = None

MODELS = (Proposal, Patch, Policy, Approval, Decision, Attempt, FindingReview, Event)


def upgrade():
    # Clone the Phase 6 table definitions into this revision before changing their schema.
    scope = "organization_id = public.app_organization() AND public.app_project_visible(organization_id, project_id)"
    edit = f"{scope} AND public.app_role(organization_id) IN ('owner', 'administrator', 'developer')"
    manage = f"{scope} AND public.app_role(organization_id) IN ('owner', 'administrator')"
    updates = {
        Proposal: "state, generation, reason",
        Approval: "state",
        Attempt: "validation_run_id, state, operation, verification, finished_at",
    }
    for model in MODELS:
        table = model.__tablename__
        model.__table__.create(op.get_bind())
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
        op.execute(f"GRANT SELECT, INSERT ON {table} TO devsecops_app")
        op.execute(f"CREATE POLICY remediation_read ON {table} FOR SELECT TO devsecops_app USING ({scope})")
        op.execute(f"CREATE POLICY remediation_insert ON {table} FOR INSERT TO devsecops_app "
                   f"WITH CHECK ({manage if model in (Decision, Policy, FindingReview, Attempt) else edit})")
        if model in updates:
            op.execute(f"GRANT UPDATE ({updates[model]}) ON {table} TO devsecops_app")
            op.execute(f"CREATE POLICY remediation_update ON {table} FOR UPDATE TO devsecops_app "
                       f"USING ({edit}) WITH CHECK ({edit})")
    for model in (Proposal, Patch, Approval, Attempt, FindingReview, Event):
        table = model.__tablename__
        op.execute(f"GRANT SELECT ON {table} TO devsecops_executor")
        op.execute(f"CREATE POLICY remediation_executor_read ON {table} FOR SELECT TO devsecops_executor USING (true)")
    for model in updates:
        table = model.__tablename__
        op.execute(f"GRANT UPDATE ({updates[model]}) ON {table} TO devsecops_executor")
        op.execute(f"CREATE POLICY remediation_executor_update ON {table} FOR UPDATE TO devsecops_executor "
                   "USING (true) WITH CHECK (true)")
    for model in (FindingReview, Event):
        table = model.__tablename__
        op.execute(f"GRANT INSERT ON {table} TO devsecops_executor")
        op.execute(f"CREATE POLICY remediation_executor_insert ON {table} FOR INSERT TO devsecops_executor WITH CHECK (true)")
    op.execute("GRANT INSERT ON ai_documents TO devsecops_executor")
    op.execute("CREATE POLICY remediation_verified_memory ON ai_documents FOR INSERT TO devsecops_executor "
               "WITH CHECK (collection = 'verified_outcomes' AND source->>'kind' = 'remediation_verification')")


def downgrade():
    op.execute("DROP POLICY remediation_verified_memory ON ai_documents")
    op.execute("REVOKE INSERT ON ai_documents FROM devsecops_executor")
    for model in reversed(MODELS):
        op.drop_table(model.__tablename__)
