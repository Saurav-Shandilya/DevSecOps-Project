# Implementation Status

All module statuses in this report are verified directly against commit `96bd9fe`, the 15 Alembic database migrations (`migrations/versions/20261210_01` through `20261210_15`), test suites (`services/api/tests/`, `apps/web/tests/`), and recorded evidence artifacts under `docs/evidence/` and `docs/screenshots/`.

## Status Legend

- **Implemented and verified:** Complete feature code, database schema, security controls, and recorded passing test/browser/fixture evidence exist in the repository.
- **Implemented with local verification:** Working feature code and local validation exist, while external production or automated multi-environment qualification remains open.
- **Implemented but external verification pending:** Code and contract tests exist, but qualification against external infrastructure/providers (e.g., private enterprise GitLab runner) has not been executed.
- **Partially implemented:** Core foundations/contracts exist, while downstream adapters or full end-to-end orchestration remain incomplete.
- **Planned:** Documented architectural target not yet built in source code.

## Subsystem Status Matrix

| Subsystem | Classification | Observed Evidence & Notes |
| --- | --- | --- |
| **Auth, Sessions, RBAC, Workspaces** | `Implemented and verified` | Argon2id hashing, CSRF, opaque cookie tokens, forced RLS (`20261210_01`), `test_foundation.py` (`8` tests), `foundation.spec.ts` (`2` tests). |
| **Repository Providers & Detector v2.0.0** | `Implemented and verified` (GitHub) / `Implemented with local verification` (GitLab) | Sealed `vault` tokens, in-memory `24 MiB` archive scan (`detection.py`), `test_phase2.py` (`12` tests), `repository-onboarding.spec.ts` (`2` tests). |
| **Masked Env Variables & Audit Logs** | `Implemented and verified` | Versioned secrets, bulk `.env` parser, write-only redaction (`variables.py`, `vault.py`), `secret_audit_logs`. |
| **Visual Pipeline Builder & `actionlint`** | `Implemented and verified` | React Flow DAG (`@xyflow/react`), 8 phases, Monaco YAML view, `actionlint 1.7.12` linting (`pipeline.spec.ts` `4` tests, `test_phase3.py` `8` tests). |
| **GitHub Actions Workflow Sync & Reconciler** | `Implemented and verified` | PR or Direct Push (`[skip ci]`), `workflow_dispatch`, job log backfill (`github_reconcile.py`), artifact ingestion, `test_github_byo.py` (`12` tests) & live workflow execution captures. |
| **Local Fixture Execution Runtime** | `Implemented and verified` | Scoped worker leases (`45s`), secret leases (`35s`), gVisor / fixture runner (`services/worker/runner.py`). |
| **Unified Security Center & 10 Scanners** | `Implemented and verified` | `Semgrep`, `Bandit`, `Gosec`, `Gitleaks`, `Trivy`, `Grype`, `Hadolint`, `Syft`, `OWASP ZAP`, plus optional `Snyk`; `test_phase4.py` (`5` tests), `security.spec.ts` (`1` test). |
| **Multi-Agent AI, MCP (`17` tools) & pgvector RAG** | `Implemented and verified` | `ai_tasks` queue, 8 agents, read-only MCP endpoint (`/ai/mcp`), hybrid FTS + vector similarity (`20261210_08`), `test_phase5.py` (`8` tests), `agents.spec.ts` (`1` test). |
| **BYO AI Gateway (`10` provider adapters)** | `Implemented and verified` | OpenRouter, OpenAI, Gemini, Anthropic, DeepSeek, Groq, Azure OpenAI, Ollama, LM Studio, Compatible; usage & embedding space reindexing. |
| **Human-Governed Remediation & Verification** | `Implemented and verified` | Unified diff generation, `remediation-writer` Git validation, SHA-256 approval digests, isolated branch/PR, independent verification (`test_phase6.py` `4` tests, `remediation.spec.ts` `2` tests). |
| **Terminal Control Plane & Web Terminal** | `Implemented with local verification` | Interactive TUI/CLI (`devsecops-cli`, `devsecops-cli.ps1`) + React page `/workspaces/:id/terminal`; Web build & ESLint CI checks passed; interactive Playwright tests not yet added. |
| **AWS EC2 Deployment & CI/CD** | `Implemented and verified` (CI workflow) / `Live external availability user-verified` | `.github/workflows/deploy-ec2.yml` runs ESLint/Vitest/Vite/Compile/Ruff and deploys via SSH to `3.108.172.154:8443` (live host unreachable from isolated sandbox for automated probe). |
| **Release Readiness & OIDC Delivery** | `Partially implemented` | Release gate checks (`delivery_releases`), target config, OIDC authorization validation (`oidc.py`), optional `delivery-broker`. External cloud cluster execution remains open. |
| **GitLab Live CI Execution & MR Verification** | `Partially implemented` | YAML export (`gitlab-ci`), repo browse, and REST commit/MR contract adapters exist (`remediation/providers.py`); live GitLab pipeline runner reconciliation is incomplete. |
| **Kubernetes / Helm Production Charts** | `Planned` | Not present in `infra/`; documented architecturally in `docs/deployment/KUBERNETES_DEPLOYMENT.md` as future target topology. |

