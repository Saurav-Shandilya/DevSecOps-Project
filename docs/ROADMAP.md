# Project Roadmap

**DevSecOps Project** follows an explicit phase-gated engineering methodology defined in [PLAN.md](../PLAN.md) and [AGENTS.md](../AGENTS.md).

## Completed & Active Phases

| Phase | Milestone Focus | Key Deliverables |
| --- | --- | --- |
| **Phase 1** | Multi-Tenant Control Plane Foundation | Argon2id auth, cookie sessions, RBAC, PostgreSQL forced RLS, Audit logs (`20261210_01`) |
| **Phase 2** | Repository Providers & Onboarding Wizard | GitHub/GitLab Vault credentials, Detector v2.0.0, masked `.env` versioning (`20261210_02`–`03`) |
| **Phase 3** | Visual Pipeline Builder & Execution Sandbox | React Flow DAG, YAML export, `executor` worker leases, `xterm.js` logs (`20261210_04`) |
| **Phase 4** | Unified Security Center & Policy Engine | 10 OSS scanners + Snyk, canonical findings, redaction, coverage gates (`20261210_05`–`07`) |
| **Phase 5** | Multi-Agent AI, MCP & pgvector RAG | 8 read-only agents, 17 MCP tools, hybrid vector/FTS RAG memory (`20261210_08`) |
| **Phase 6** | Governed AI Remediation & Verification | Unified diff validation, isolated Git refs, SHA-256 approvals, re-verification (`20261210_09`) |
| **BYO GitHub Actions Migration** | Native GitHub Actions + Multi-Provider AI | 8-phase workflow compiler, `actionlint 1.7.12`, reconciler, 10 AI providers (`20261210_15`) |
| **Operational Extensions** | Terminal Control Plane & EC2 CI/CD | Interactive `devsecops-cli`, Web `/terminal`, Direct/PR sync options, `.github/workflows/deploy-ec2.yml` |

## Current Review Gate & Near-Term Horizon (Phase 7 & Beyond)

Per [AGENTS.md](../AGENTS.md), **Phase 7 (`20261210_10`–`11`) release/deployment foundation** and Phase 5+ extensions operate under explicit review gates:

1. **Production Delivery Driver Integration (Phase 7 Completion):** Connect `delivery_targets` and OIDC authorizations to pluggable remote Kubernetes / AWS ECS / SSH deployment executors with automated post-deploy HTTP probe rollback.
2. **Full GitLab CI Native Reconciliation:** Extend the GitHub webhook/reconciler pattern (`github_reconcile.py`) to GitLab pipeline jobs, artifacts, and Merge Request remediation status loops.
3. **Kubernetes Helm Deployment Topology:** Package the 10-container architecture (`api`, `web`, `vault`, `source`, `ai-gateway`, `ai-worker`, `remediation-writer`, `executor`, `postgres`, `redis`) into Helm manifests with NetworkPolicies mirroring Compose zones.
4. **Workspace Cost & Quota Dashboards:** Expose richer per-project LLM token spend analytics and automated anomaly caps in the UI.
5. **Licensing & Public Open-Source Release:** Adopt an explicit OSI-approved `LICENSE` file and contributor CLA/code-of-conduct standards.

