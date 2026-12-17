# DevSecOps Project — Complete Technical Handbook

> **Official Project Name:** DevSecOps Project  
> **Repository:** https://github.com/Saurav-Shandilya/DevSecOps-Project  
> **Live Deployment:** https://3.108.172.154:8443/  
> **Verified Against Commit:** `96bd9fe` (Database Schema Revision `20261210_15`)  
> **PDF Export Note:** No automated headless PDF renderer (`pandoc`, `wkhtmltopdf`, `weasyprint`) is installed in this build environment. To export cleanly to PDF locally, open this Markdown handbook in VS Code / Typora or run `pandoc docs/COMPLETE_PROJECT_HANDBOOK.md -o DevSecOps-Project-Handbook.pdf --toc`.

---

## Table of Contents

1. [Executive Summary](#1-executive-summary)
2. [Problem Statement](#2-problem-statement)
3. [Proposed Solution & Core Capabilities](#3-proposed-solution--core-capabilities)
4. [Benefits & Personas](#4-benefits--personas)
5. [Implementation Status & Maturity Matrix](#5-implementation-status--maturity-matrix)
6. [Technology Stack & Architectural Rationales](#6-technology-stack--architectural-rationales)
7. [System Architecture (C4 Levels 1–4)](#7-system-architecture-c4-levels-14)
8. [Control Plane vs. Execution Plane](#8-control-plane-vs-execution-plane)
9. [Complete User Workflow (20 Steps)](#9-complete-user-workflow-20-steps)
10. [Repository Integration & Snapshot Detection](#10-repository-integration--snapshot-detection)
11. [Pipeline Builder & 8-Phase DAG](#11-pipeline-builder--8-phase-dag)
12. [GitHub Actions & GitLab CI Integration](#12-github-actions--gitlab-ci-integration)
13. [Real-Time Monitoring, SSE Logs & Terminal Control Plane](#13-real-time-monitoring-sse-logs--terminal-control-plane)
14. [Unified Security Center & 10 Containerized Scanners](#14-unified-security-center--10-containerized-scanners)
15. [Multi-Agent AI Architecture (8 Agents + Remediation)](#15-multi-agent-ai-architecture-8-agents--remediation)
16. [Model Context Protocol (MCP) Architecture (17 Read-Only Tools)](#16-model-context-protocol-mcp-architecture-17-read-only-tools)
17. [RAG & Agent Memory Architecture (pgvector + FTS)](#17-rag--agent-memory-architecture-pgvector--fts)
18. [Bring Your Own AI (BYO AI) Providers & Routing](#18-bring-your-own-ai-byo-ai-providers--routing)
19. [Evidence-Based Root Cause Analysis](#19-evidence-based-root-cause-analysis)
20. [Governed Remediation, Approvals & Verification](#20-governed-remediation-approvals--verification)
21. [Database Schema & PostgreSQL RLS (67 Tables)](#21-database-schema--postgresql-rls-67-tables)
22. [Complete API Overview](#22-complete-api-overview)
23. [Security, Secrets Vaulting & Threat Model](#23-security-secrets-vaulting--threat-model)
24. [Deployment & Operations (Local Docker, Windows, AWS EC2 CI/CD)](#24-deployment--operations-local-docker-windows-aws-ec2-cicd)
25. [Visual UI Walkthrough (Verified Screenshots)](#25-visual-ui-walkthrough-verified-screenshots)
26. [Testing, CI/CD Gates & Observed Results](#26-testing-cicd-gates--observed-results)
27. [Competitive Positioning](#27-competitive-positioning)
28. [Developer Guide Summary](#28-developer-guide-summary)
29. [Known Limitations & Troubleshooting](#29-known-limitations--troubleshooting)
30. [Future Roadmap & Glossary](#30-future-roadmap--glossary)

---

## 1. Executive Summary

**DevSecOps Project** is an Agentic AI-powered DevSecOps control plane and multi-tenant delivery platform. It bridges source repositories, automated stack analysis, visual CI/CD DAG editing, native GitHub Actions execution, multi-scanner security normalization, multi-agent root-cause diagnostics, and cryptographically bound human-approved remediation—turning fragmented CI/CD tools into a closed-loop **`Detect -> Analyze -> Plan -> Remediate -> Verify -> Learn`** engineering lifecycle.

---

## 2. Problem Statement

Engineering teams wrestle with manual YAML pipeline sprawl, incompatible scanner schemas (`Semgrep`, `Bandit`, `Gosec`, `Gitleaks`, `Trivy`, `Grype`, `Hadolint`, `Syft`, `OWASP ZAP`), silent false-green builds caused by missing scanner coverage, slow console triage, unsafe unredacted LLM prompts, and AI-suggested fixes never re-tested against CI gates. Detailed breakdown: [PROBLEM_STATEMENT.md](PROBLEM_STATEMENT.md).

---

## 3. Proposed Solution & Core Capabilities

- **Intelligent Control Plane:** Compiles validated 8-phase workflows without replacing GitHub Actions runners.
- **Trust Boundary Isolation:** Splits `api`, `vault`, `source`, `remediation-writer`, `executor`, `ai-gateway`, `ai-worker`, `web`, `postgres`, and `redis` across five segmented Docker networks (`edge`, `services`, `data`, `source-egress`, `model-egress`).
- **Closed-Loop Accountability:** Every AI observation cites stored `ai_evidence` rows from 17 read-only MCP tools; every remediation diff passes human SHA-256 approval, isolated PR branch creation, and fresh rerun verification.
- See full module matrix in [CORE_CAPABILITIES.md](CORE_CAPABILITIES.md).

---

## 4. Benefits & Personas

Serves **Individual Developers**, **Small Teams**, **DevOps Engineers**, **Security-Conscious Organizations**, and **Students/Researchers** through zero boilerplate YAML setup, consolidated security posture, multi-provider AI cost flexibility, strict multi-tenant PostgreSQL Row-Level Security, and auditable patch verification. See [BENEFITS_AND_USE_CASES.md](BENEFITS_AND_USE_CASES.md).

---

## 5. Implementation Status & Maturity Matrix

- **Implemented & Verified:** Auth/RBAC/RLS (`Phase 1`), GitHub Repo Discovery & Detector v2.0.0 & Masked Vars (`Phase 2`), Visual DAG Builder & Local Fixture Sandbox (`Phase 3`), 10-Scanner Security Center (`Phase 4`), 8-Agent MCP & pgvector RAG (`Phase 5`), Governed Remediation & Verification (`Phase 6`), Native GitHub Actions Sync/Reconcile & 10 BYO AI Providers (`BYO Migration 20261210_15`).
- **Implemented with Local Verification:** Interactive CLI/TUI (`devsecops-cli`), Web Terminal (`/workspaces/:id/terminal`), AWS EC2 CI/CD deploy pipeline (`.github/workflows/deploy-ec2.yml`).
- **Partially Implemented:** Release/Deployment cloud cluster execution drivers (`Phase 7` ledger & OIDC auth complete); Live GitLab CI runner job reconciliation.
- **Planned:** Kubernetes/Helm manifests and explicit OSS `LICENSE` adoption.
- Full verification details: [IMPLEMENTATION_STATUS.md](IMPLEMENTATION_STATUS.md).

---

## 6. Technology Stack & Architectural Rationales

| Layer | Verified Core Technologies & Versions |
| --- | --- |
| **Frontend** | React `19.2.3`, TypeScript `5.9.3`, Vite `7.3.8`, React Router DOM `7.18.7`, TanStack Query `5.90.12`, Tailwind CSS `4.1.18`, `@xyflow/react` `13.0.3`, Monaco Editor `0.53.0`, Recharts `3.11.3`, Radix UI Dialog `1.1.15`, Geist/JetBrains Mono `5.2.8` |
| **Backend** | Python `3.12`, FastAPI `0.166.0`, Uvicorn `0.38.0`, SQLAlchemy `2.0.45`, Alembic `1.17.2`, `psycopg[binary]` `3.3.2`, `argon2-cffi` `25.1.0`, `cryptography` `51.0.1`, `PyNaCl` `1.6.2`, `httpx` `0.28.1`, `PyYAML` `6.0.3`, `actionlint` `1.7.12` |
| **Data & Proxy** | PostgreSQL `18` + `pgvector` `0.8.2`, Redis `7.4-alpine` (`redis-py 7.1.0`), Nginx `1.28-alpine` |
| **Scanners & QA** | `Semgrep 1.145.0`, `Bandit 1.9.2`, `Gosec 2.22.11`, `Gitleaks 8.24.3`, `Trivy 0.67.2`, `Grype 0.121.3`, `Hadolint v2.14.0`, `Syft v1.54.1`, `OWASP ZAP 2.16.1/2.17.0`, `Snyk 1.1296.2`, `pytest 9.0.2`, `ruff 0.14.10`, `vitest 4.1.12`, `playwright 1.65.2`, `eslint 9.39.2` |

See rationales and tradeoffs in [TECHNOLOGY_STACK.md](TECHNOLOGY_STACK.md).

---

## 7. System Architecture (C4 Levels 1–4)

```mermaid
flowchart LR
    Operator["Operator (Web UI or CLI)"] -->|HTTPS :8443| Edge["Nginx Proxy + React SPA"]
    Edge --> API["FastAPI Control Plane"]
    API --> PG["PostgreSQL 18 + pgvector + RLS"]
    API --> Redis["Redis Pub/Sub + Rate Limits"]
    API --> Vault["Vault AES-256-GCM"]
    API --> Source["Source Broker"]
    API --> Writer["Remediation Git Writer"]
    AIW["AI Worker"] --> Gateway["AI Gateway"]
    Source --> GitHub["GitHub Actions & APIs"]
    Gateway --> LLM["BYO AI Providers"]
```

Deep dives: [SYSTEM_ARCHITECTURE.md](architecture/SYSTEM_ARCHITECTURE.md), [FRONTEND_ARCHITECTURE.md](architecture/FRONTEND_ARCHITECTURE.md), [BACKEND_ARCHITECTURE.md](architecture/BACKEND_ARCHITECTURE.md), and [ARCHITECTURE_DIAGRAMS.md](diagrams/ARCHITECTURE_DIAGRAMS.md).

---

## 8. Control Plane vs. Execution Plane

Untrusted build scripts, tests, and scanners execute inside GitHub Actions runners (`ubuntu-24.04` or `self-hosted`) or isolated `executor` worker containers holding zero direct PostgreSQL or `vault` master credentials. Secret leases expire in `35s`; worker claims expire in `45s`. See [CONTROL_EXECUTION_PLANES.md](architecture/CONTROL_EXECUTION_PLANES.md).

---

## 9. Complete User Workflow (20 Steps)

Covers Registration -> Workspace Creation -> Setup Gate (GitHub/GitLab + AI Provider) -> Repo/Branch Picker -> Detector v2.0.0 -> Env Vars -> Visual Pipeline Builder -> `actionlint` YAML -> Direct Push / PR Sync -> Live Execution & Log Streaming -> Security Center -> AI Stage-Fix -> Diff Proposal -> Approval Center -> Isolated Branch PR -> Independent Verification -> Release & OIDC Deployment. See [USER_WORKFLOW.md](user-guide/USER_WORKFLOW.md).

---

## 10. Repository Integration & Snapshot Detection

**Detector v2.0.0** streams compressed tarballs in memory (`24 MiB` archive / `96 MiB` expanded / `8000` files max), excludes `.git`, `node_modules`, and live `.env` secrets, and identifies **Go**, **JavaScript/TypeScript**, **Python**, **Java**, **Static**, **Dockerfiles**, **Compose**, and `.env.example` / code environment lookups. See [REPOSITORY_IMPORT.md](user-guide/REPOSITORY_IMPORT.md) & [PROJECT_ONBOARDING.md](user-guide/PROJECT_ONBOARDING.md).

---

## 11. Pipeline Builder & 8-Phase DAG

Compiles topological graphs across:
1. Initialization (`Resolve pinned source`, dependencies)
2. Build
3. Automated Testing
4. Source Security (`Gitleaks`, `Semgrep`, `Bandit`, `Gosec`, `Trivy`, `Grype`, optional `Snyk`)
5. Container Security (`Hadolint`, `Trivy image`, `Grype image`)
6. Dynamic Security (`OWASP ZAP passive`)
7. Packaging & Release (`Syft SBOM` CycloneDX + SPDX, `Collect local outputs`)
8. Deployment (Approval & OIDC gated)

See [PIPELINE_GENERATION.md](pipelines/PIPELINE_GENERATION.md) & [PIPELINE_GRAPH_MODEL.md](pipelines/PIPELINE_GRAPH_MODEL.md).

---

## 12. GitHub Actions & GitLab CI Integration

- **GitHub Actions:** Compiles `.github/workflows/devsecops.yml`, verifies with `actionlint 1.7.12`, pushes via Direct Push (`[skip ci]`) or Pull Request, sets `paths-ignore: ['.github/workflows/**']`, seals repo secrets via PyNaCl Libsodium, dispatches `workflow_dispatch`, and reconciles job states, ZIP artifacts, and console logs continuously (`github_reconcile.py`).
- **GitLab CI:** Repo search, webhook signature check, `.gitlab-ci.yml` export, and MR REST adapters exist; native runner execution reconciliation remains partial.
- Details: [GITHUB_ACTIONS.md](pipelines/GITHUB_ACTIONS.md), [GITLAB_CI.md](pipelines/GITLAB_CI.md), [WORKFLOW_SYNCHRONIZATION.md](pipelines/WORKFLOW_SYNCHRONIZATION.md).

---

## 13. Real-Time Monitoring, SSE Logs & Terminal Control Plane

- **Web UI:** Live stage progress bars, `@xyflow/react` run graph animation, filterable console log terminal, **Stage Failure Analysis & Action Report** card with one-click **Launch Agent**, **Launch Remediation**, **Rerun**, and **Open in Terminal**.
- **CLI / TUI & Web Terminal:** Manage the entire platform cleanly via `./devsecops-cli`, `.\devsecops-cli.ps1`, or `/workspaces/:id/terminal`. See [EXECUTION_MONITORING.md](user-guide/EXECUTION_MONITORING.md) & [TERMINAL_CONTROL_PLANE.md](user-guide/TERMINAL_CONTROL_PLANE.md).

---

## 14. Unified Security Center & 10 Containerized Scanners

Normalizes findings across all scanners into `security_findings`, strips raw secret values cleanly (`redact()`, `--redact=100`, `--ignore-nosec`, `--disable-nosem`, `--ignore-gitleaks-allow`), validates `manifest.json` image/subject digests, enforces workspace severity policies, and blocks missing scanner coverage from passing silently. See [SECURITY_SCANNERS.md](pipelines/SECURITY_SCANNERS.md) & [POLICY_GATES.md](pipelines/POLICY_GATES.md).

---

## 15. Multi-Agent AI Architecture (8 Agents + Remediation)

Includes **`planner`**, **`code`**, **`build`**, **`test`**, **`security`**, **`release`**, **`deployment`**, and **`incident-response`** agents backed by `ai_tasks` async workers, plus the **`remediation`** synthesis service. Enforces strict citations distinguishing `observations` (`evidence_ids` checked by `source_exists()`) from `hypotheses`. See [AGENT_ARCHITECTURE.md](ai/AGENT_ARCHITECTURE.md) & [AGENT_RESPONSIBILITIES.md](ai/AGENT_RESPONSIBILITIES.md).

---

## 16. Model Context Protocol (MCP) Architecture (17 Read-Only Tools)

Authenticated Streamable HTTP endpoint (`POST /api/v1/organizations/{org_id}/projects/{project_id}/ai/mcp`, revisions `2025-11-25` & `2025-06-18`) exposing 17 read-only tools (`project_metadata`, `pinned_repository_file`, `pipeline_logs`, `build_results`, `test_reports`, `security_findings`, `scanner_reports`, `sbom_components`, `policy_evaluation`, `release_artifacts`, `release_readiness`, `deployment_evidence`, `compare_executions`, `execution_events`, `search_memory`, `approved_documentation`, `remediation_status`) capped at 3s SQL timeout and 20 items. See [MCP_ARCHITECTURE.md](ai/MCP_ARCHITECTURE.md).

---

## 17. RAG & Agent Memory Architecture (pgvector + FTS)

Combines PostgreSQL `ts_rank_cd` full-text search with `pgvector 0.8.2` cosine similarity (`<=>`) across 14 project-scoped expiring collections (`project_docs`, `scanner_docs`, `tool_docs`, `advisories`, `run_failures`, `verified_build_fixes`, `verified_test_fixes`, `verified_dependency_fixes`, etc.), `1050`-char chunking, and versioned BYO embedding namespaces (`byo-<sha256>`). See [RAG_ARCHITECTURE.md](ai/RAG_ARCHITECTURE.md) & [AGENT_MEMORY.md](ai/AGENT_MEMORY.md).

---

## 18. Bring Your Own AI (BYO AI) Providers & Routing

Supports **`openrouter`**, **`openai`**, **`gemini`**, **`anthropic`**, **`deepseek`**, **`groq`**, **`azure-openai`**, **`ollama`**, **`lm-studio`**, and SSRF-allowlisted **`compatible`** providers, with per-agent model overrides, automatic transient error fallback, daily token/micro-dollar budgets, and dual workspace+project external evidence sharing opt-in. See [AI_PROVIDERS.md](ai/AI_PROVIDERS.md).

---

## 19. Evidence-Based Root Cause Analysis

Automatically or manually triages stage errors (`run_failed`, `build_failed`, `test_failed`, `scan_completed`, `critical_finding`, `gate_blocked`) by fetching bounded logs, test results, prior comparisons, and file excerpts, publishing cited findings cleanly over SSE. See [ROOT_CAUSE_ANALYSIS.md](ai/ROOT_CAUSE_ANALYSIS.md).

---

## 20. Governed Remediation, Approvals & Verification

Synthesizes line-pinned unified diffs (`proposals.py`), validates repository trees (`remediation-writer` / GitHub contents), requires SHA-256 `Approval` binding (four-eyes review on teams; sole-manager fallback for single-manager workspaces), applies only to isolated `remediation-<id>` branches/PRs (`[skip ci]`), verifies recovery via independent CI rerun + comparable coverage checks, and indexes verified solutions into RAG memory. See [REMEDIATION.md](user-guide/REMEDIATION.md) & [HUMAN_IN_THE_LOOP.md](ai/HUMAN_IN_THE_LOOP.md).

---

## 21. Database Schema & PostgreSQL RLS (67 Tables)

Managed via **15 Alembic revisions** (`20261210_01`..`15`) spanning Auth/Orgs (`8` tables), Repositories/Onboarding/Variables (`15` tables), Pipelines/GitHub Executions (`17` tables), Security (`4` tables), AI/RAG (`9` tables), Remediation (`8` tables), and Releases/Deployments (`6` tables). Enforces `FORCE ROW LEVEL SECURITY` on runtime role `app_runtime`. Full table list: [DATABASE_ARCHITECTURE.md](architecture/DATABASE_ARCHITECTURE.md).

---

## 22. Complete API Overview

REST, SSE, MCP, and Webhook routes under `/api/v1` and `/webhooks` plus isolated internal RPC endpoints on `vault`, `source`, `ai-gateway`, `remediation-writer`, `executor`, and `delivery-broker`. Full route catalog: [API_REFERENCE.md](developer-guide/API_REFERENCE.md).

---

## 23. Security, Secrets Vaulting & Threat Model

End-to-end AES-256-GCM AAD sealing in `vault`, Argon2id password hashing, SHA-256 cookie sessions, Redis login rate-limiting, PyNaCl GitHub variable sealing, SSRF metadata blocking, archive bomb / zip-slip limits, and immutable audit trails. Full matrix: [SECURITY_ARCHITECTURE.md](governance/SECURITY_ARCHITECTURE.md) & [THREAT_MODEL.md](governance/THREAT_MODEL.md).

---

## 24. Deployment & Operations (Local Docker, Windows, AWS EC2 CI/CD)

- **Local Linux/macOS/Windows:** `./infra/scripts/setup-dev.sh` or `.\infra\scripts\setup-dev.ps1`, then `docker compose up --build --wait`.
- **AWS EC2 Live Stack (`https://3.108.172.154:8443/`):** Ubuntu 24.04 (`t3.medium` + 2 GB swap minimum; `t3.large` recommended), continuous push-to-`main` deploys via [.github/workflows/deploy-ec2.yml](../.github/workflows/deploy-ec2.yml).
- Runbooks: [AWS_DEPLOYMENT.md](deployment/AWS_DEPLOYMENT.md), [BACKUP_AND_RESTORE.md](deployment/BACKUP_AND_RESTORE.md), [OPERATIONS_RUNBOOK.md](deployment/OPERATIONS_RUNBOOK.md).

---

## 25. Visual UI Walkthrough (Verified Screenshots)

| Surface | Captured Screenshot |
| --- | --- |
| **Workspace Light / Dark Dashboard** | ![Overview](screenshots/phase1/overview-desktop.png) |
| **Onboarding Repository & Stack Detection** | ![Detection](screenshots/phase2/project-detection.png) |
| **Pipeline Builder (Go 1.22)** | ![Pipeline Builder](screenshots/github-byo/pipeline-go-122-builder.png) |
| **Security Center** | ![Security Center](screenshots/phase4/security-center.png) |
| **AI Investigation & Tool Citations** | ![AI Investigation](screenshots/phase5/investigation-orchestration.png) |
| **Remediation Diff & Approval Center** | ![Monaco Diff](screenshots/phase6/monaco-diff.png) |

---

## 26. Testing, CI/CD Gates & Observed Results

Repository test inventory includes **`57` backend pytest functions** (`7` files across real PostgreSQL + pgvector), **`4` Vitest component unit tests**, and **`13` Playwright Chromium E2E tests**, gated in CI by ESLint, Vitest, TypeScript (`tsc --noEmit`), Vite build, Python compile checks, and Ruff. Historical phase acceptance gates are archived cleanly in [PLAN.md](../PLAN.md) and [TESTING.md](../TESTING.md).

---

## 27. Competitive Positioning

Contrasted honestly against **GitHub Actions**, **GitHub Copilot Autofix**, **GitLab CI/CD**, **Jenkins**, **Snyk**, and **SonarQube** with official documentation links in [COMPETITIVE_POSITIONING.md](COMPETITIVE_POSITIONING.md).

---

## 28. Developer Guide Summary

Codebase map, ESLint React 19 Hook purity rules, FastAPI `Scope`/`ScopedProject`/`lock_project` patterns, Alembic RLS migration checklist, and extension tutorials for agents, providers, and scanners: [docs/developer-guide/](developer-guide/DEVELOPMENT_SETUP.md).

---

## 29. Known Limitations & Troubleshooting

Covers GitLab CI runner partial status, remote cluster deployer pending status, Ollama container removal from Compose (`AI_LOCAL_MODEL_ORIGINS` workaround), self-signed dev certificates, Windows Docker pipe startup, and absence of a repository `LICENSE`. See [LIMITATIONS.md](LIMITATIONS.md) & [TROUBLESHOOTING.md](getting-started/TROUBLESHOOTING.md).

---

## 30. Future Roadmap & Glossary

Tracks Phase 7 external deployment drivers, full GitLab reconciliation, Kubernetes Helm charts, and formal OSS licensing alongside canonical definitions across [ROADMAP.md](ROADMAP.md) and [GLOSSARY.md](GLOSSARY.md).

