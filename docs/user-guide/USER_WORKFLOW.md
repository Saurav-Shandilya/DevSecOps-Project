# User Workflow Guide

This guide walks through all 20 steps of the **DevSecOps Project** user journey, noting which stages execute end-to-end against GitHub Actions and which remain partially implemented or fixture-scoped.

## Complete 20-Step Lifecycle

| Step | Action | Interface / Surface | Observed Status |
| --- | --- | --- | --- |
| **1** | **Register or Sign In** | `/auth/register`, `/auth/login` | Working (`Argon2id` + HTTP-only session cookie) |
| **2** | **Create or Join Workspace** | `/workspaces/new`, `/join?token=...` | Working (first workspace created or invited via token) |
| **3** | **Connect GitHub or GitLab** | Workspace Setup Gate / Repositories | Working (encrypted credential storage in `vault`) |
| **4** | **Connect AI Provider** | AI Agents -> AI Settings | Working (`OpenRouter`, `OpenAI`, `Gemini`, `Anthropic`, `DeepSeek`, `Groq`, local adapters) |
| **5** | **Select Repository & Branch** | Import Step 1 (`repository-selection.png`) | Working (live search + branch selection + head SHA) |
| **6** | **Automatic Repository Detection** | Import Step 2 (`POST /onboarding/detect`) | Working (`JS/TS`, `Python`, `Go`, `Java`, `Static`, Dockerfiles, `.env` refs) |
| **7** | **Configure Project & Masked Variables** | Import Step 2 & Settings (`variables`) | Working (build/test commands, runtime, masked write-only vars) |
| **8** | **Generate Visual Pipeline DAG** | Step 3 Pipeline Builder | Working (React Flow DAG across 8 phases) |
| **9** | **Customize Stages & Inspect YAML** | Pipeline Builder + Monaco YAML | Working (drag/add/remove stages, `actionlint 1.7.12` validation) |
| **10** | **Review Workflow & Launch Strategy** | Step 4 (`Pull Request` vs `Direct Push`) | Working (`POST /pipeline/github/workflows` + `synchronize`) |
| **11** | **Synchronize Native Workflow** | GitHub Contents/Branch/PR APIs | Working (`.github/workflows/devsecops.yml` synced with `[skip ci]`) |
| **12** | **Execute via GitHub Actions** | GitHub Runners (`ubuntu-24.04` / self-hosted) | Working (webhook + reconciliation loop tracks `github_executions`) |
| **13** | **Monitor Stages & Streaming Logs** | Execution Dashboard / Terminal Control Plane | Working (stage graph, progress cards, log viewer, artifact download) |
| **14** | **Investigate Failures with AI** | Execution `Stage Failure Report` / AI Agents | Working (triggers `planner`/`build`/`test`/`security` MCP agents) |
| **15** | **Generate & Review Remediation Patch** | `Launch Remediation` + Monaco Diff | Working (evidence-grounded unified diff validated against pinned tree) |
| **16** | **Approve or Reject Changes** | Approval Center (`approve`, `reject`, `revise`) | Working (SHA-256 digest binding; supports solo manager or dual reviewer) |
| **17** | **Apply to Isolated Branch / PR** | `remediation-<proposal_id>` branch + PR | Working (pushed via `source` / `remediation-writer`) |
| **18** | **Re-Execute & Verify Fix** | Verification Run + Comparison View | Working (compares test/build recovery & scanner coverage) |
| **19** | **Package & Evaluate Release Readiness** | Releases (`/releases`) | Implemented in ledger/gates (`delivery_releases`) |
| **20** | **Authorize & Verify Deployment** | Deployments & Environments | Partially implemented (OIDC auth + target checks exist; remote cluster deployer pending) |

## Dual Interface Parity: Web UI vs. Terminal Control Plane

Nearly every operational step from Step 3 onward can be executed either visually in the React 19 UI or interactively via `./devsecops-cli` / **Workspace -> Terminal**. See [TERMINAL_CONTROL_PLANE.md](TERMINAL_CONTROL_PLANE.md).

