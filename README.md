# DevSecOps Project

**Agentic AI-powered DevSecOps orchestration platform combining intelligent repository analysis, visual pipeline construction, native GitHub Actions execution, multi-scanner security aggregation, multi-agent root cause analysis, and human-governed remediation with independent verification.**

[![CI/CD Deploy to EC2](https://github.com/Saurav-Shandilya/DevSecOps-Project/actions/workflows/deploy-ec2.yml/badge.svg)](https://github.com/Saurav-Shandilya/DevSecOps-Project/actions/workflows/deploy-ec2.yml)
![React 19](https://img.shields.io/badge/Frontend-React%2019.2.3-2563EB?style=flat-square)
![FastAPI 0.166](https://img.shields.io/badge/Backend-FastAPI%200.166.0-16A34A?style=flat-square)
![PostgreSQL 18 + pgvector](https://img.shields.io/badge/Database-PostgreSQL%2018%20%2B%20pgvector%200.8.2-336791?style=flat-square)
![Docker Compose](https://img.shields.io/badge/Runtime-Docker%20Compose-2496ED?style=flat-square)
![License](https://img.shields.io/badge/License-None%20Configured-64748B?style=flat-square)

- **GitHub Repository:** https://github.com/Saurav-Shandilya/DevSecOps-Project
- **Live AWS EC2 Application:** https://3.108.172.154:8443/
- **Documentation Hub:** [docs/README.md](docs/README.md) · **Consolidated Handbook:** [docs/COMPLETE_PROJECT_HANDBOOK.md](docs/COMPLETE_PROJECT_HANDBOOK.md) · **Diagram Library:** [docs/diagrams/ARCHITECTURE_DIAGRAMS.md](docs/diagrams/ARCHITECTURE_DIAGRAMS.md)

---

## Navigation

| Audience | Recommended Entry Point |
| --- | --- |
| First-time User | [Quick Start](#quick-start) · [Live Demo](#live-demo) · [User Workflow Guide](docs/user-guide/USER_WORKFLOW.md) |
| Evaluator / Architect | [Project Overview](docs/PROJECT_OVERVIEW.md) · [System Architecture](docs/architecture/SYSTEM_ARCHITECTURE.md) · [Implementation Status](docs/IMPLEMENTATION_STATUS.md) |
| Platform / DevOps Engineer | [AWS EC2 Deployment](docs/deployment/AWS_DEPLOYMENT.md) · [GitHub Actions Sync](docs/pipelines/GITHUB_ACTIONS.md) · [Security Governance](docs/governance/SECURITY_ARCHITECTURE.md) |
| Contributor / Developer | [Developer Guide](docs/developer-guide/DEVELOPMENT_SETUP.md) · [API Reference](docs/developer-guide/API_REFERENCE.md) · [Contributing](CONTRIBUTING.md) |

---

## Project Overview

**DevSecOps Project** is a multi-tenant control plane and orchestration platform built to remove the manual friction between source repositories, CI/CD workflow authoring, static/container/dynamic security scanners, failure triage, and code remediation.

Traditional DevSecOps toolchains scatter repository detection, build scripts, YAML pipelines, vulnerability scanners (Semgrep, Bandit, Gosec, Gitleaks, Trivy, Grype, Hadolint, Syft, OWASP ZAP), raw logs, and pull-request patches across disconnected dashboards. Developers spend significant effort writing boilerplate CI workflows, diagnosing cryptic scanner failures, and manually verifying whether a proposed fix actually resolved the underlying issue without introducing regressions.

Rather than replacing existing execution ecosystems such as **GitHub Actions**, DevSecOps Project acts as the **intelligent control plane** above them:

1. **Deterministic Repository Inspection** reads repository manifests, lockfiles, Dockerfiles, compose definitions, and environment variable references inside bounded in-memory snapshot limits (`24 MiB` archive / `96 MiB` expanded / `8000` member files max).
2. **DAG-Based Pipeline Synthesis & Visual Builder** compiles a validated directed acyclic graph (DAG) spanning up to eight logical delivery phases and exports linted native `.github/workflows/devsecops.yml` workflows (validated with `actionlint 1.7.12`).
3. **Centralized Execution & Evidence Tracking** synchronizes native workflows into GitHub Actions (via pull request or direct commit with `[skip ci]`), reconciles runs/jobs/logs/artifacts, normalizes scanner SARIF/JSON reports into canonical findings, and streams live status over Server-Sent Events (SSE) and the interactive Terminal Control Plane.
4. **Closed-Loop Multi-Agent AI & Governed Remediation** dispatches specialized investigation agents grounded in read-only **Model Context Protocol (MCP)** evidence tools and **PostgreSQL + pgvector** RAG memory, generates deterministic unified diffs, enforces **human-in-the-loop immutable approval bindings** (checksum, base SHA, policy, action), applies changes only to isolated remediation branches/PRs, and runs an independent validation pipeline before marking an issue resolved.

---

## Problem Statement

Modern engineering teams face recurring operational bottlenecks when building secure delivery pipelines:

- **High CI/CD boilerplate overhead:** Every repository requires repetitive workflow YAML, pinned scanner images, artifact collection rules, and environment wiring.
- **Fragmented security visibility:** SAST, secret detection, SCA, container scanning, SBOM generation, Dockerfile linting, and DAST tools output incompatible schemas (SARIF, CycloneDX, custom JSON) without cross-run deduping or missing-coverage detection.
- **Blind failure investigation:** When builds, tests, or scanners fail, engineers manually sift through CI console output without structured provenance linking logs, commit SHAs, dependencies, and prior regressions.
- **Unsafe or unverified AI fixes:** Unconstrained code assistants lack policy boundaries, see raw secrets, bypass peer/manager review, or claim success without re-running the failing test and scanner suite on the exact patched commit.
- **Credential sprawl:** Passing repository PATs, deployment keys, or AI API keys into general-purpose application containers or prompt contexts creates severe lateral-movement risks.

---

## Proposed Solution

DevSecOps Project solves these problems through strict **trust-domain isolation** and a closed-loop delivery engine:

- **Strict Secret Write-Only Brokerage (`vault` service):** AES-256-GCM envelope encryption binds credentials to `(purpose, organization_id, subject_id)`. API callers, logs, prompts, and frontend views never receive plaintext tokens after submission; only dedicated boundary services (`source`, `ai-gateway`) redeem credentials on demand.
- **Immutable Canonical Pipeline Graph:** A typed PostgreSQL-backed pipeline graph enforces acyclic dependencies, unique stage names, explicit scanner policy gates, and deterministic serialization to GitHub Actions YAML.
- **Unified Scanner Normalization & Provenance:** Ten containerized scanners plus CycloneDX/SPDX SBOM generation feed allowlisted parsers (`scanner`, `category`, `rule`, `severity`, `file`, `line`, `cwe`, `advisories`, `package`, `installed`, `fixed`, `purl`) with full SHA-256 image digest verification.
- **Evidence-Grounded Multi-Agent Investigation (`ai-worker` + `ai-gateway`):** Eight specialized agents query 17 read-only MCP tools bounded by SQL `statement_timeout` and strict PII/secret redaction, publishing cited observations separated from unverified hypotheses.
- **Human-Governed Remediation & Independent Verification (`remediation` + `remediation-writer`):** AI or deterministic proposals produce unified diffs constrained to safe path patterns and verified repository trees, sealed behind cryptographic approval checksums and verified against fresh rerun execution and comparable scanner coverage.

---

## Core Capabilities & Implementation Status

Every capability below is labeled according to observed repository source code, migrations, tests, and recorded evidence (`96bd9fe`):

| # | Capability | Implementation Status | Summary of Observed Reality |
| --- | --- | --- | --- |
| 1 | **Multi-Tenant Auth & RBAC Workspaces** | `Implemented and verified` | Argon2id password hashing, opaque SHA-256 cookie sessions, workspace memberships (`owner`, `admin`, `developer`, `viewer`), invitations, CSRF tokens, forced PostgreSQL RLS across tenant tables. |
| 2 | **Repository Connection & Onboarding Wizard** | `Implemented and verified` (GitHub App & PAT/OAuth metadata); `Implemented with local verification` (GitLab transport) | Encrypted credential storage, live GitHub repo/branch/commit lookup, bounded snapshot detector v2.0.0 (`JavaScript/TypeScript`, `Python`, `Go`, `Java`, `Static`, Dockerfiles, Compose, `.env.example`). |
| 3 | **Automated Pipeline Generation & Visual Builder** | `Implemented and verified` | React Flow interactive DAG editor, stage library across 8 phases, variable ref wiring, Monaco YAML preview/review, `actionlint 1.7.12` validation, GitHub Actions & GitLab CI exporters. |
| 4 | **Native GitHub Actions Execution & Tracking** | `Implemented and verified` | Pull Request or Direct Push (with `[skip ci]`) synchronization of `.github/workflows/devsecops.yml`, workflow dispatch, webhook + background reconciler, job log backfill, artifact zip ingestion, SSE log/event streaming. |
| 5 | **Local Fixture Execution Runtime** | `Implemented and verified` | Dedicated `executor` worker with gVisor/trusted-fixture profiles, scoped ephemeral worker leases (`45s`) and secret leases (`35s`), real offline scanner execution for synthetic repos. |
| 6 | **Unified Security Center & Policy Gates** | `Implemented and verified` | Canonical normalized findings for `Semgrep`, `Bandit`, `Gosec`, `Gitleaks`, `Trivy`, `Grype`, `Hadolint`, `Syft`, `OWASP ZAP`, and `Snyk` (optional); workspace severity blocking thresholds; CycloneDX/SPDX handling. |
| 7 | **Multi-Agent AI Investigation (`mcp` + RAG)** | `Implemented and verified` | Async DB-backed `ai_tasks` queue, 8 specialized agents, 17 read-only MCP tools (`/ai/mcp`), hybrid `pgvector 0.8.2` + `ts_rank_cd` RAG memory (`14` collections, `384`-dim `all-minilm` or BYO embeddings), streaming findings chat. |
| 8 | **Bring Your Own AI (BYO AI)** | `Implemented and verified` | Catalog supporting `openrouter`, `openai`, `gemini`, `anthropic`, `deepseek`, `groq`, `ollama`, `lm-studio`, `azure-openai`, and SSRF-checked `compatible` endpoints; per-agent overrides & fallback routing; token/cost accounting. |
| 9 | **Governed AI Remediation & Diff Approval** | `Implemented and verified` | Unified diff generation, deterministic base-SHA validation, sole-manager / dual-reviewer governance, SHA-256 approval digests, isolated branch/PR creation on GitHub & private Git volume, post-apply independent re-verification. |
| 10 | **Terminal Control Plane & Web Terminal** | `Implemented with local verification` | Interactive TUI/CLI (`devsecops-cli`, `devsecops-cli.ps1`) and embedded browser terminal (`/workspaces/:id/terminal`) supporting workspace onboarding, execution tracking, AI triage, and remediation flows. |
| 11 | **Releases & Deployments** | `Partially implemented` | Release provenance gate checks, immutable release records, GitHub OIDC deployment target authorization & rollback records exist; live Kubernetes / cloud cluster deployers are not yet wired to external providers. |
| 12 | **GitLab CI Native Execution** | `Partially implemented` | YAML export (`.gitlab-ci.yml`), repository search, and webhook helpers exist; primary live remote pipeline execution and PR/MR remediation verification focus on GitHub Actions. |
| 13 | **Local Compose Ollama Container** | `Removed from Compose` (Adapter retained) | `ollama` service was removed from `compose.yaml` per workspace direction; external `ollama` / `lm-studio` endpoints remain selectable in AI Provider settings. |

See [docs/IMPLEMENTATION_STATUS.md](docs/IMPLEMENTATION_STATUS.md) and [docs/LIMITATIONS.md](docs/LIMITATIONS.md) for detailed scope and pending qualifications.

---

## Unique Value Proposition

DevSecOps Project implements a **closed-loop, evidence-driven, human-governed** security and delivery lifecycle:

```text
Detect ──▶ Analyze ──▶ Plan ──▶ Remediate ──▶ Verify ──▶ Learn
  │           │         │           │            │          │
Scanners &  8 Agents  DAG &      Unified Diff  Independent Verified
Execution   + 17 MCP  Policy    + Cryptographic Pipeline   RAG Memory
Telemetry   Tools     Gates      Approval      & Coverage  Ingestion
```

Unlike standalone CI runners (which execute scripts without AI root-cause context) or unconstrained coding assistants (which lack pipeline provenance and immutable security gates), DevSecOps Project binds every AI claim to stored evidence records and verifies every fix against fresh execution telemetry.

---

## Live Demo

- **URL:** https://3.108.172.154:8443/
- **Repository:** https://github.com/Saurav-Shandilya/DevSecOps-Project
- **Hosting:** Deployed via `.github/workflows/deploy-ec2.yml` to AWS EC2 running the full Docker Compose stack behind Nginx TLS on port `8443`.

### Accessing the Live Instance

1. Navigate to `https://3.108.172.154:8443/` in your browser.
2. **Self-signed TLS notice:** Development deployments terminate TLS using an instance-generated self-signed X.509 certificate (`infra/nginx/certs/localhost.crt`) unless a custom CA-signed certificate and domain are configured. Accept the browser security warning for test usage, or verify the certificate fingerprint when connecting over `devsecops-cli`.
3. Click **Create an account** (minimum 12-character password), then create your workspace.
4. Connect a **GitHub App / PAT** credential and configure an **AI Provider** (for example, OpenRouter, OpenAI, Gemini, Anthropic, Groq, or DeepSeek) in **AI Settings** to unlock automated pipeline generation and AI failure remediation.

> **Security & Verification Note:** No administrator credentials or tokens are published in documentation. Automated verification of the live AWS host could not be run from within this isolated build environment; verify availability in your browser or with `curl -k https://3.108.172.154:8443/api/v1/health/ready`.

---

## Technology Stack

Versions below are verified directly from [apps/web/package.json](apps/web/package.json), [apps/web/Dockerfile](apps/web/Dockerfile), [services/api/requirements.txt](services/api/requirements.txt), [services/api/requirements-dev.txt](services/api/requirements-dev.txt), [services/api/Dockerfile](services/api/Dockerfile), [services/worker/Dockerfile.scanners](services/worker/Dockerfile.scanners), and [compose.yaml](compose.yaml).

### Frontend

| Category | Technology | Verified Version | Purpose |
| --- | --- | --- | --- |
| UI Library | React / React DOM | `19.2.3` | Component rendering & hooks architecture |
| Language & Build | TypeScript / Vite | `5.9.3` / `7.3.8` | Strict static typing & fast ESM bundling |
| Routing & State | React Router DOM / TanStack Query | `7.18.7` / `5.90.12` | Workspace URL routing, caching, live polling/SSE sync |
| Styling & Components | Tailwind CSS / `@tailwindcss/vite` / Radix UI | `4.1.18` / `1.1.15` (Dialog) | Semantic light/dark design tokens & accessible dialogs |
| Pipeline DAG UI | `@xyflow/react` | `13.0.3` | Visual DAG builder & live stage graph inspection |
| Code & YAML Editor | Monaco Editor (`@monaco-editor/react`) | `4.7.0` (`monaco-editor 0.53.0`) | Interactive YAML preview and remediation diff viewer |
| Metrics & Charts | Recharts | `3.11.3` | Execution trends and severity distributions |
| Icons & Typography | `lucide-react` / Geist / JetBrains Mono | `0.562.0` / `5.2.8` / `5.2.8` | Self-hosted CSP-compliant fonts and crisp UI icons |

### Backend, Database & Infrastructure

| Category | Technology | Verified Version | Purpose |
| --- | --- | --- | --- |
| Web Framework | FastAPI / Uvicorn | `0.166.0` / `0.38.0` | Typed REST & SSE control-plane API and internal microservices |
| Python Runtime | Python (Slim Bookworm) | `3.12` | Control plane, workers, vault, gateway, CLI |
| ORM & Migrations | SQLAlchemy / Alembic / `psycopg[binary]` | `2.0.45` / `1.17.2` / `3.3.2` | Schema management (`15` revisions through `20261210_15`) & RLS queries |
| Primary Database | PostgreSQL (`pgvector/pgvector`) | PostgreSQL `18` / `pgvector 0.8.2` | Multi-tenant relational ledger, full-text search, and vector similarity |
| Cache & Pub/Sub | Redis | `7.4-alpine` (`redis-py 7.1.0`) | Auth rate limiting & real-time execution/investigation wakeups |
| Cryptography & Auth | `argon2-cffi` / `cryptography` / `PyNaCl` | `25.1.0` / `51.0.1` / `1.6.2` | Password hashing, AES-256-GCM vault sealing, GitHub webhook/secret crypto |
| HTTP & Config | `httpx` / `pydantic-settings` / `PyYAML` | `0.28.1` / `2.14.2` / `6.0.3` | Async upstream calls, validated env config, YAML processing |
| Workflow Linting | `actionlint` | `1.7.12` | Static verification of generated GitHub Actions workflows |
| Edge Reverse Proxy | Nginx | `1.28-alpine` | TLS termination (`:8443`), SPA static hosting, `/api/` & `/webhooks/` proxy, CSP |
| Containerization | Docker Engine + Docker Compose v2 | Multi-stage Dockerfiles | 10 runtime containers + `migrate` + optional profiles |

### Security Scanners & Testing

| Category | Tools & Verified Versions |
| --- | --- |
| SAST & Secrets | `Semgrep 1.145.0` · `Bandit 1.9.2` · `Gosec 2.22.11` · `Gitleaks 8.24.3` |
| SCA, Containers & SBOM | `Trivy 0.67.2` · `Grype 0.121.3` · `Syft 1.54.1` · `Hadolint 2.14.0` · `Snyk 1.1296.2` (optional external) |
| DAST | `OWASP ZAP 2.16.1` (GitHub workflow) / `2.17.0` (fixture worker fallback) |
| Backend Quality | `pytest 9.0.2` · `ruff 0.14.10` |
| Frontend Quality | `Vitest 4.1.12` · `@testing-library/react 16.3.1` · `Playwright 1.65.2` · `ESLint 9.39.2` |

### Supported AI Providers (BYO AI Gateway)

`OpenRouter` · `OpenAI` · `Google Gemini` · `Anthropic Claude` · `DeepSeek` · `Groq` · `Azure OpenAI` · `Ollama` · `LM Studio` · `OpenAI-Compatible (SSRF-allowlisted)`

---

## System Architecture

DevSecOps Project cleanly separates untrusted workloads and secret brokerage from the core web/API plane across four isolated Docker Compose networks (`edge`, `services`, `data`, `source-egress`, `model-egress`).

```mermaid
flowchart TB
    Dev["Developer / Operator\n(Web UI and Terminal CLI)"] -->|HTTPS :8443| Proxy["Nginx Edge Proxy\n(TLS + CSP + SSE Proxy)"]

    subgraph ControlPlane["DevSecOps Control Plane (Internal Services Network)"]
        Web["React 19 SPA\n(Nginx Static Assets)"]
        API["FastAPI Control Plane\n(Auth, Projects, Pipelines, Security, Remediation)"]
        AIWorker["AI Investigation Worker\n(8 Agents + 17 MCP Tools)"]
        SourceSvc["Source Integration Service\n(GitHub/GitLab Snapshots and Dispatch)"]
        Vault["Secret Vault Service\n(AES-256-GCM Envelope Keys)"]
        AIGateway["AI Model Gateway\n(Only Redeems AI Keys)"]
        RemWriter["Remediation Git Writer\n(Isolated Diff Validation and Refs)"]
        Executor["Pipeline Broker / Fixture Executor\n(Leased Worker Sandbox)"]
    end

    subgraph DataPlane["Isolated Data Network (Internal Only)"]
        PG[("PostgreSQL 18 + pgvector 0.8.2\nRow-Level Security + FTS + Vectors")]
        Redis[("Redis 7.4\nRate Limit + SSE Pub/Sub")]
    end

    subgraph ExternalPlane["External Egress and Execution Plane"]
        GitHub["GitHub API and GitHub Actions\n(.github/workflows/devsecops.yml + Scanners)"]
        GitLab["GitLab API"]
        LLM["Configured AI Providers\n(OpenRouter / OpenAI / Gemini / Anthropic / Local)"]
    end

    Proxy --> Web
    Proxy --> API
    API --> PG
    API --> Redis
    API --> Vault
    API --> SourceSvc
    API --> RemWriter
    API --> Executor
    AIWorker --> PG
    AIWorker --> Redis
    AIWorker --> AIGateway
    AIGateway --> Vault
    AIGateway --> LLM
    SourceSvc --> Vault
    SourceSvc --> GitHub
    SourceSvc --> GitLab
    GitHub -->|Signed Webhooks / API Poll| Proxy
```

> Explore all 30 architecture, sequence, ER, security, and deployment diagrams in [docs/diagrams/ARCHITECTURE_DIAGRAMS.md](docs/diagrams/ARCHITECTURE_DIAGRAMS.md).

---

## User Workflow

From initial signup to verified remediation and deployment tracking:

1. **Register or Sign In** (`/auth/register` or `/auth/login` with Argon2id + session cookie).
2. **Create or Join a Workspace** (`/workspaces/new` or invitation token at `/join`).
3. **Connect GitHub or GitLab** in **Workspace Settings / Repositories** (`GitHub App` or `PAT`, stored write-only in `vault`).
4. **Configure an AI Provider** in **AI Settings** (e.g., OpenRouter, OpenAI, Gemini, Anthropic, or self-hosted endpoint; run `/probe` check and optionally assign per-agent overrides).
5. **Select Repository & Branch** in Step 1 of Project Onboarding (`/import`).
6. **Automatically Analyze Repository** (`POST /onboarding/detect`) to inspect languages, frameworks, Dockerfiles, ports, services, and required env keys.
7. **Configure Build & Runtime Settings** and masked **Environment Variables / Secrets** (`onboarding/build`, `variables`).
8. **Generate & Customize Visual Pipeline** in Step 3 (**Pipeline Builder**: React Flow DAG + Stage Library + live Monaco YAML preview validated by `actionlint`).
9. **Validate Policy Gates & Deployment Targets** (workspace severity limits and optional OIDC target bindings).
10. **Review & Launch** — preview exact workflow diff and launch via **Pull Request** or **Direct Push + Workflow Dispatch** (`[skip ci]` prevents duplicate CI push triggers).
11. **Monitor Execution Live** in the execution tracking dashboard (stage DAG graph, progress cards, live `xterm.js` log viewer, test metrics, downloadable artifacts) or **Terminal Control Plane**.
12. **Review Security Center** for deduplicated Semgrep/Bandit/Gosec/Gitleaks/Trivy/Grype/Hadolint/Syft/ZAP findings, SBOMs, and coverage gaps.
13. **Launch Multi-Agent AI Investigation** manually or automatically when a stage fails (`Launch Agent` / contextual assistant).
14. **Inspect AI Root Cause Report** linking every observation directly to logs, file lines, findings, or historical RAG memory.
15. **Generate & Review Remediation Patch** (`Launch Remediation`), examining the Monaco before/after unified diff, risk score, and deterministic checks.
16. **Human Approval Decision** in **Approval Center** (cryptographically bound to the patch SHA-256 digest, base SHA, action, and policy revision).
17. **Apply to Isolated Branch / PR** (`remediation-<proposal_id>`) pushed with `[skip ci]` metadata and pull-request link.
18. **Independent Verification Run** executes tests and comparable security scanners on the patched commit before closing the finding or recording verified RAG memory.
19. **Package Release** once release readiness gates (`artifacts`, `SBOM`, `tests`, `security`) pass.
20. **Authorize & Track Deployment Rollouts** and target health events (`delivery_deployments`).

---

## Pipeline Architecture (8 Logical Phases)

Every generated pipeline maps stages onto a topological DAG organized across eight standardized phases ([services/api/devsecops/pipelines/graph.py](services/api/devsecops/pipelines/graph.py) and [github_workflow.py](services/api/devsecops/pipelines/github_workflow.py)):

| Phase | Logical Role | Typical Stages & Scanners | Gate & Execution Semantics |
| --- | --- | --- | --- |
| **1. Initialization** | Resolve commit source, environment, runtime setup | `Resolve pinned source` (`checkout`) · `Dependency installation` | Mandatory root node; pins exact commit SHA and runner (`ubuntu-24.04` or `self-hosted`). |
| **2. Build** | Compile binaries / bundles / application artifacts | `Build` (`Go`, `Node`, `Python`, `Java`) · custom build command | Sequential on Initialization; emits build artifacts and digests. |
| **3. Automated Testing** | Execute unit/integration test suites | `Test` (`go test`, `vitest`, `pytest`, `junit`) | Runs after Build; extracts passed/failed/skipped test counts into `execution_test_results`. |
| **4. Source Security** | Static code, secret, and dependency manifest analysis | `Gitleaks` · `Semgrep` · `Bandit` · `Gosec` · `Trivy fs` · `Grype fs` · `Snyk` | Parallel fan-out after source/build; high/critical findings evaluate workspace policy thresholds. |
| **5. Container Security** | Dockerfile linting & container image vulnerability scanning | `Hadolint` · `Trivy image` · `Grype image` | Parallel fan-out when a `Dockerfile` is detected; records `subject_digest` provenance. |
| **6. Dynamic Security** | Runtime passive HTTP assessment against preview container | `OWASP ZAP (passive)` | Spins up ephemeral container on localhost, polls health endpoint, runs `zap-baseline.py`. |
| **7. Packaging & Release** | SBOM synthesis, artifact inventory, release gate checks | `Syft SBOM` (`CycloneDX` + `SPDX`) · `Collect local outputs` | Aggregates verified run artifacts & reports; blocks release if coverage gaps exist. |
| **8. Deployment** | Controlled OIDC delivery & health verification | `Deploy` (gated by approval + OIDC token exchange) | Requires valid deployment authorization and passes target health checks before completion. |

---

## AI Agent Architecture

DevSecOps Project uses **Level 2 semi-autonomous AI**: agents can investigate autonomously and draft diffs, **never** merge directly to protected branches, execute arbitrary shell commands on the host, or approve their own patches.

| Agent | Role & Focus | Granted Read-Only MCP Tools |
| --- | --- | --- |
| `planner` | Triages failures, evaluates blockers, coordinates multi-agent strategy | `project_metadata`, `policy_evaluation`, `search_memory`, `approved_documentation` |
| `code` | Inspects pinned repository files and source-level build/lint errors | `pinned_repository_file`, `project_metadata`, `build_results`, `pipeline_logs`, `approved_documentation` |
| `build` | Diagnoses compiler, bundler, Dockerfile build, and dependency resolution failures | `pipeline_logs`, `build_results`, `project_metadata`, `compare_executions`, `pinned_repository_file` |
| `test` | Investigates assertion failures, flaky suites, and historical regressions | `test_reports`, `pipeline_logs`, `compare_executions`, `pinned_repository_file` |
| `security` | Correlates CWEs, CVE advisories, SBOM components, and scanner coverage | `security_findings`, `scanner_reports`, `sbom_components`, `pinned_repository_file`, `approved_documentation` |
| `release` | Verifies release readiness across artifacts, test reports, SBOMs, and gates | `release_readiness`, `policy_evaluation`, `release_artifacts`, `sbom_components`, `scanner_reports` |
| `deployment` | Analyzes rollout state, target bindings, and failed HTTP health probes | `deployment_evidence`, `policy_evaluation`, `project_metadata`, `release_artifacts`, `approved_documentation` |
| `incident-response` | Correlates execution timeline events, historical runs, and shared incident memory | `execution_events`, `compare_executions`, `search_memory`, `pipeline_logs` |
| **Remediation Service** | Synthesizes evidence-grounded unified diff proposals in `remediation` module | Bounded pinned files + Stage/Finding/Investigation evidence → Human Approval → Isolated PR/Branch |

---

## Terminal Control Plane

Operators can manage the entire platform from either a native terminal or directly inside the web dashboard (**Workspace Navigation -> Terminal** or **Open in Terminal** from any pipeline execution):

- **Host CLI / TUI:** Run `./devsecops-cli` (Linux/macOS) or `.\devsecops-cli.ps1` (Windows PowerShell) — launches the Python package inside the running `api` container with persistent session storage.
- **Web Terminal (`/workspaces/:id/terminal`):** Interactive dark terminal emulator supporting `help`, `status`, `workspaces`, `projects`, `use <project>`, `onboard`, `build`, `sync`, `run`, `logs`, `security`, `ai analyze`, `remediate`, `approve`, `apply`, and `clear`.

---

## Screenshots

Genuine captures stored in [docs/screenshots/](docs/screenshots/) from verified browser journeys:

### Workspace Overview, Onboarding & Repository Selection
| Overview (Desktop Light) | Dark Mode Overview | Repository Selection | Project Detection |
| --- | --- | --- | --- |
| ![Overview Desktop](docs/screenshots/phase1/overview-desktop.png) | ![Overview Dark](docs/screenshots/phase1/overview-dark.png) | ![Repository Selection](docs/screenshots/phase2/repository-selection.png) | ![Project Detection](docs/screenshots/phase2/project-detection.png) |

### Visual Pipeline Builder, Execution & Security Center
| Pipeline Builder (Go 1.22) | Live Pipeline Execution & Logs | Security Center | Redacted Secret Finding |
| --- | --- | --- | --- |
| ![Go 1.22 Pipeline Builder](docs/screenshots/github-byo/pipeline-go-122-builder.png) | ![Execution Logs](docs/screenshots/phase3/execution-logs-desktop.png) | ![Security Center](docs/screenshots/phase4/security-center.png) | ![Secret Redacted](docs/screenshots/phase4/secret-finding-redacted.png) |

### Multi-Agent AI Investigation, BYO AI Routing & Remediation Approvals
| AI Investigation & Graph | AI Providers & Routing | Remediation Diff (Monaco) | Approval Center |
| --- | --- | --- | --- |
| ![Investigation Orchestration](docs/screenshots/phase5/investigation-orchestration.png) | ![AI Providers](docs/screenshots/github-byo/ai-providers.png) | ![Monaco Diff](docs/screenshots/phase6/monaco-diff.png) | ![Approval Center](docs/screenshots/phase6/approval-center.png) |

---

## Quick Start

### Prerequisites

- **Docker** (`Docker Engine` with **Docker Compose v2**) — on Windows, use **Docker Desktop** with the WSL 2 backend running (`4 GB+` RAM recommended).
- **OpenSSL** (bundled with Git for Windows, macOS, and Linux) to generate the development TLS certificate.
- **Bash** (Linux/macOS/WSL) or **PowerShell 5.1+** (Windows).

### 1. Clone and Initialize Secrets & TLS

```bash
git clone https://github.com/Saurav-Shandilya/DevSecOps-Project.git
cd DevSecOps-Project
```

**Linux / macOS / WSL:**
```bash
./infra/scripts/setup-dev.sh
```

**Windows (PowerShell):**
```powershell
.\infra\scripts\setup-dev.ps1
```

Both scripts copy `.env.example` to `.env`, populate all 13 internal secret/password tokens with `32`-byte random hex values, and create a self-signed certificate under `infra/nginx/certs/`.

### 2. Start the Platform Stack

```bash
docker compose up --build --wait
```

This runs Alembic database migrations (`migrate` one-shot container) and boots all 10 runtime containers (`postgres`, `redis`, `vault`, `source`, `remediation-writer`, `executor`, `ai-gateway`, `ai-worker`, `api`, `web`).

### 3. Open the Application & Verify Health

- **Web Application:** https://localhost:8443
- **Health Check:**
  ```bash
  curl -k https://localhost:8443/api/v1/health/ready
  ```
- **Launch Terminal Control Plane:**
  - Linux/macOS: `./devsecops-cli`
  - Windows PowerShell: `.\devsecops-cli.ps1`

### 4. View Logs & Stop Services

```bash
# View container status and logs
docker compose ps
docker compose logs -f api ai-worker

# Stop containers (preserve database volumes)
docker compose down

# Stop containers and wipe volumes for a clean reset
docker compose down -v
```

---

## Documentation Index

| Document | Description |
| --- | --- |
| **[docs/README.md](docs/README.md)** | Full categorized documentation portal |
| **[docs/COMPLETE_PROJECT_HANDBOOK.md](docs/COMPLETE_PROJECT_HANDBOOK.md)** | Single-file consolidated 30-section project handbook |
| **[docs/diagrams/ARCHITECTURE_DIAGRAMS.md](docs/diagrams/ARCHITECTURE_DIAGRAMS.md)** | 30 validated Mermaid architecture, workflow, ER, and security diagrams |
| **[docs/getting-started/QUICK_START.md](docs/getting-started/QUICK_START.md)** | Step-by-step installation, setup scripts, and troubleshooting |
| **[docs/user-guide/USER_WORKFLOW.md](docs/user-guide/USER_WORKFLOW.md)** | End-to-end operator guide across UI and Terminal Control Plane |
| **[docs/architecture/SYSTEM_ARCHITECTURE.md](docs/architecture/SYSTEM_ARCHITECTURE.md)** | 4-level C4 architecture, network zones, and internal service design |
| **[docs/ai/AGENT_ARCHITECTURE.md](docs/ai/AGENT_ARCHITECTURE.md)** | Multi-agent orchestration, MCP tools, pgvector RAG, and BYO AI |
| **[docs/pipelines/PIPELINE_LIFECYCLE.md](docs/pipelines/PIPELINE_LIFECYCLE.md)** | DAG model, YAML exporter, GitHub Actions sync, and 10 scanners |
| **[docs/integrations/GITHUB_APP_SETUP.md](docs/integrations/GITHUB_APP_SETUP.md)** | GitHub App / PAT permissions, webhooks, GitLab setup, and OIDC |
| **[docs/deployment/AWS_DEPLOYMENT.md](docs/deployment/AWS_DEPLOYMENT.md)** | AWS EC2 production setup, HTTPS, backups, scaling, and CI/CD |
| **[docs/developer-guide/API_REFERENCE.md](docs/developer-guide/API_REFERENCE.md)** | Complete REST, SSE, MCP, and internal service endpoints |
| **[docs/governance/SECURITY_ARCHITECTURE.md](docs/governance/SECURITY_ARCHITECTURE.md)** | Auth, RBAC, PostgreSQL RLS, secret vaulting, and threat model |
| **[docs/examples/GO_PROJECT.md](docs/examples/GO_PROJECT.md)** | Full walkthrough for Go (`GoTask-API`), Node, Python, Java, & multi-service |
| **[ARCHITECTURE.md](ARCHITECTURE.md) · [DATABASE.md](DATABASE.md) · [API.md](API.md) · [SECURITY.md](SECURITY.md)** | Core repository architecture, schema, API, and security contracts |
| **[PIPELINE.md](PIPELINE.md) · [AI_AGENTS.md](AI_AGENTS.md) · [REPOSITORIES.md](REPOSITORIES.md) · [SCANNERS.md](SCANNERS.md)** | Core domain engineering specifications |
| **[PLAN.md](PLAN.md) · [TESTING.md](TESTING.md) · [DESIGN_SYSTEM.md](DESIGN_SYSTEM.md) · [CHANGELOG.md](CHANGELOG.md)** | Phase roadmap, verification evidence, design tokens, and changelog |

---

## Project Status

- **Phases 1–6 & BYO GitHub Actions Migration:** Implemented across 15 database migrations (`20261210_01` to `20261210_15`), verified in real PostgreSQL + pgvector tests and Chromium E2E captures, and actively extended with open-loop OpenRouter/BYO LLM execution, Web Terminal + CLI, and GitHub Actions EC2 CI/CD deployment.
- **Phase 7 & Future Roadmap:** Interactive rollout/release ledgers and delivery broker infrastructure exist; external cloud cluster deployers, GitLab native live pipeline reconciliation, and multi-tenant Kubernetes Helm charts are tracked for subsequent phases.
- Detailed acceptance gates live in [PLAN.md](PLAN.md), [TESTING.md](TESTING.md), and [docs/IMPLEMENTATION_STATUS.md](docs/IMPLEMENTATION_STATUS.md).

---

## Contributing, Support & License

- **Contributing:** See [CONTRIBUTING.md](CONTRIBUTING.md) for local setup, linting (`ruff`, `eslint`), type checking (`tsc --noEmit`), and test execution rules.
- **Security Issues:** Report vulnerabilities privately following [SECURITY.md](SECURITY.md) rather than opening public GitHub issues with credential or exploit details.
- **Support / Bugs:** Open an issue in [Saurav-Shandilya/DevSecOps-Project](https://github.com/Saurav-Shandilya/DevSecOps-Project/issues) with sanitized container logs and steps to reproduce.
- **License:** **No license file (`LICENSE`) is currently present in this repository.** Usage, redistribution, and modification rights are not yet assigned under an open-source license; contact the repository maintainer before redistributing or licensing downstream builds.
