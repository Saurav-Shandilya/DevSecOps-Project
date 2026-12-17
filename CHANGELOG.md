# Changelog

All notable changes and phase milestones implemented in **DevSecOps Project** are documented in this file.

## Unreleased (Platform Operationalization, Live GitHub Actions, BYO AI & Terminal Control Plane)

### Added
- **Terminal Control Plane & Web Terminal:** Added CLI/TUI client and interactive controller under `services/api/devsecops/cli/` (`devsecops-cli`, `devsecops-cli.ps1`) and embedded browser terminal page at `/workspaces/:id/terminal` (`apps/web/src/terminal/web-terminal.tsx`), accessible from workspace navigation and execution views.
- **Direct Push & Pull Request Workflow Sync Options:** Pipeline Builder **Review & Launch** now supports both Pull Request review and Direct Push + immediate workflow dispatch (`[skip ci]` commit marker + workflow `paths-ignore` to prevent duplicate CI runs).
- **AWS EC2 CI/CD Pipeline:** Added `.github/workflows/deploy-ec2.yml` verifying frontend ESLint/Vitest/TypeScript/Vite build and Python compile/Ruff lint before deploying over SSH to EC2.
- **Redesigned Execution Analysis & Remediation Experience:** Added stage-level failure report panel (`Stage Failure Analysis & Action Report`), direct stage-fix agent trigger, automatic GitHub Actions job log backfill (`_ingest_job_logs`, `backfill_missing_logs`), GitHub failed-stage remediation support, and sole-workspace-manager approval fallback in `remediation/governance.py`.
- **Comprehensive Project Documentation:** Added full architectural, user, AI, pipeline, integration, deployment, governance, developer, and example documentation in `docs/`, `CONTRIBUTING.md`, [docs/COMPLETE_PROJECT_HANDBOOK.md](docs/COMPLETE_PROJECT_HANDBOOK.md), and 30 validated Mermaid diagrams in [docs/diagrams/ARCHITECTURE_DIAGRAMS.md](docs/diagrams/ARCHITECTURE_DIAGRAMS.md).

### Changed
- **Windows Setup Compatibility:** Added PowerShell parity scripts (`infra/scripts/setup-dev.ps1`, `infra/scripts/run-fixture-worker.ps1`, `infra/scripts/update-scanner-databases.ps1`) with LF line endings and OpenSSL/.NET TLS cert generation.
- **AI Provider Streamlining:** Removed the bundled `ollama` container from `compose.yaml` while retaining the `ollama`, `lm-studio`, `openrouter`, `openai`, `gemini`, `anthropic`, `deepseek`, `groq`, `azure-openai`, and SSRF-allowlisted `compatible` protocol adapters in `services/api/devsecops/agents/providers.py`.
- **Workspace Onboarding Gate:** Enforced setup wizard guidance on dashboard until at least one repository provider (GitHub/GitLab) and enabled AI provider are connected.

---

## Historical Phase Milestones (Approved Phases 1–6 & GitHub BYO Migration)

### GitHub Actions & BYO AI Migration (Migration `20261210_15`)
- Added native 8-phase GitHub Actions YAML compiler and `actionlint 1.7.12` validation (`services/api/devsecops/pipelines/github_workflow.py`).
- Added immutable workflow revisions, installation-scoped dispatch, webhook delivery deduplication (`github_app_deliveries`), artifact zip ingestion, and reconciliation workers.
- Added multi-provider AI catalog (`ai_model_providers`), per-agent overrides, project external-sharing flags (`ai_project_sharing`), usage/cost ledgers, and versioned embedding reindexing (`pgvector`).

### Phase 7 Foundation (`20261210_10` – `20261210_11`)
- Implemented Release provenance ledgers (`delivery_releases`) and Deployment targets/rollouts/OIDC authorizations (`delivery_targets`, `delivery_deployments`, `delivery_approvals`, `delivery_events`, `delivery_authorizations`), plus optional `delivery-broker` profile.

### Phase 6 — Governed Remediation & Independent Verification (`20261210_09`)
- Added proposal generation, deterministic Git diff validation, isolated `remediation-writer` bare Git store, immutable SHA-256 approval digests, and post-apply re-verification loops.

### Phase 5 — Multi-Agent AI & RAG (`20261210_08`)
- Added async `ai_tasks` orchestration queue, 8 read-only agents, 17 MCP tools at `/ai/mcp`, `pgvector` hybrid semantic/keyword RAG memory, and scoped streaming assistant.

### Phase 4 — Unified Security Center (`20261210_05` – `20261210_06`)
- Added 10 offline/container scanners + Snyk adapter, canonical findings deduplication, secret redaction, missing-coverage gating, and organization scan policies.

### Phase 3 — Visual Pipeline Builder & Fixture Runtime (`20261210_04`)
- Added DAG stage graph, `execution_policies`, `executor` lease broker, `xterm.js` streaming logs, and GitHub/GitLab YAML exporters.

### Phase 2 — Repository Providers & Project Onboarding (`20261210_02`)
- Added GitHub/GitLab encrypted connections, repository detector v2.0.0, versioned environment variables, and secret audit logs.

### Phase 1 — Multi-Tenant Foundation (`20261210_01`)
- Added Argon2id auth, cookie sessions, RBAC workspaces, PostgreSQL forced Row-Level Security, and audited governance logs.
