# Database Architecture

**DevSecOps Project** uses **PostgreSQL 18** (`pgvector/pgvector:0.8.2-pg18-bookworm`) managed via **Alembic 1.17.2** across **15 migrations (`20261210_01` through `20261210_15`)** and **67 relational tables**.

## Complete Verified Schema Inventory (67 Tables)

### 1. Foundation, Identity & Workspaces (`models.py`, `20261210_01`)
`users`, `user_preferences`, `sessions`, `organizations`, `memberships`, `invitations`, `projects`, `audit_logs`

### 2. Repositories, Onboarding & Secrets (`repositories/models.py`, `20261210_02`–`03`, `20261210_12`–`15`)
`provider_connections`, `repository_connections`, `detection_reports`, `project_services`, `onboarding_drafts`, `project_environments`, `environment_variables`, `environment_variable_versions`, `configuration_versions`, `configuration_variable_refs`, `project_memberships`, `secret_audit_logs`, `repository_webhooks`, `webhook_deliveries`, `github_app_deliveries`

### 3. Pipelines, Execution Telemetry & GitHub Actions (`pipelines/models.py`, `github_models.py`, `20261210_04`, `13`–`15`)
`execution_workers`, `execution_policies`, `pipeline_definitions`, `pipeline_versions`, `pipeline_stages`, `pipeline_stage_dependencies`, `pipeline_runs`, `stage_runs`, `stage_attempts`, `execution_secret_leases`, `execution_events`, `execution_logs`, `execution_test_results`, `execution_artifacts`, `github_workflow_revisions`, `github_executions`, `github_variable_synchronizations`

### 4. Security Scanning & Policy (`scanning/models.py`, `20261210_05`–`07`)
`security_scan_reports`, `security_findings`, `security_observations`, `organization_scan_policies`

### 5. Multi-Agent AI, MCP Evidence & RAG Memory (`agents/models.py`, `20261210_08`, `14`)
`ai_settings`, `ai_conversations`, `ai_investigations`, `ai_tasks`, `ai_events`, `ai_evidence`, `ai_documents`, `ai_model_providers`, `ai_project_sharing`

### 6. Governed Remediation & Approvals (`remediation/models.py`, `20261210_09`, `14`–`15`)
`remediation_proposals`, `remediation_patches`, `remediation_approval_policies`, `remediation_approvals`, `remediation_decisions`, `remediation_attempts`, `remediation_finding_reviews`, `remediation_events`

### 7. Releases & Deployments (`releases/models.py`, `deployments/models.py`, `20261210_10`–`11`, `15`)
`delivery_releases`, `delivery_targets`, `delivery_deployments`, `delivery_approvals`, `delivery_events`, `delivery_authorizations`

## Database Roles & Row-Level Security (RLS)

1. **`devsecops` (Owner role):** Used exclusively by `migrate` to run Alembic DDL (`CREATE TABLE`, `ENABLE ROW LEVEL SECURITY`, `FORCE ROW LEVEL SECURITY`).
2. **`app_runtime` (`DB_APP_PASSWORD`, created in `infra/postgres/10-runtime-role.sh`):** Non-superuser role used by `api`. Subject to forced RLS (`current_setting('app.organization_id', true)`), guaranteeing cross-tenant read/write impossibility at the SQL engine layer even if an application query omits a filter.
3. **`execution_runtime` & `ai_runtime` (`EXECUTION_DB_PASSWORD`, `AI_DB_PASSWORD`):** Minimal role accounts scoped specifically to execution leasing and async AI queues/documents.
4. **Vector & FTS Indexing:** `ai_documents` combines PostgreSQL `to_tsvector('simple', content)` with `pgvector` embeddings indexed per `embedding_model` space (`all-minilm` 384-dim or BYO `byo-<sha256>` spaces).

