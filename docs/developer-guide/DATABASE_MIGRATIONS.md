# Database Migrations Guide

All schema changes across **DevSecOps Project** are managed versioned SQL/Python revisions via **Alembic 1.17.2** inside [migrations/versions/](../../migrations/versions/).

## Current Revision Chain (`20261210_01` – `20261210_15`)

1. `20261210_01_foundation.py` — Users, sessions, organizations, memberships, invitations, projects, audit logs + RLS functions
2. `20261210_02_repositories.py` — Providers, repositories, detection reports, variables, webhooks, drafts
3. `20261210_03_onboarding_repair.py` — Onboarding draft/version adjustments
4. `20261210_04_execution.py` — Pipeline definitions, versions, stages, runs, logs, results, artifacts, worker leases
5. `20261210_05_security.py` — Security reports, canonical findings, observations
6. `20261210_06_organization_scanning.py` — Organization scan policies
7. `20261210_07_security_findings_retention.py` — Retention & finding indexing updates
8. `20261210_08_ai_investigations.py` — `ai_settings`, investigations, tasks, evidence, `ai_documents` (`pgvector`)
9. `20261210_09_remediation.py` — Remediation proposals, patches, approvals, decisions, attempts, reviews
10. `20261210_10_releases.py` — `delivery_releases`
11. `20261210_11_deployments.py` — `delivery_targets`, deployments, approvals, events
12. `20261210_12_github_provider_migration.py` — GitHub App delivery & provider extensions
13. `20261210_13_github_execution_models.py` — `github_workflow_revisions`, `github_executions`, `github_variable_synchronizations`
14. `20261210_14_byo_ai_and_authorizations.py` — `ai_model_providers`, `ai_project_sharing`, `delivery_authorizations`
15. `20261210_15_github_migration_complete.py` — Finalizes GitHub execution columns (`last_event_at`) & policy bindings

## Authoring Rules

- Never alter or delete already-committed revisions (`20261210_01`..`15`). Always add a new sequential migration.
- Every tenant-owned table created in a new migration **must** apply `ENABLE ROW LEVEL SECURITY`, `FORCE ROW LEVEL SECURITY`, and a tenant isolation policy referencing `app.organization_id`, plus grant CRUD permissions to `app_runtime`.
- Always test both upgrade and downgrade paths against PostgreSQL:
  ```bash
  docker compose run --rm migrate sh -c "alembic downgrade -1 && alembic upgrade head"
  ```

