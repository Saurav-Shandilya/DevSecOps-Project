# System Architecture (4-Level C4 Model)

This specification models **DevSecOps Project** across all four architectural zoom levels directly grounded in [compose.yaml](../../compose.yaml), [services/api](../../services/api/), [apps/web](../../apps/web/), and [infra/nginx](../../infra/nginx/). For full visual diagrams, see [diagrams/ARCHITECTURE_DIAGRAMS.md](../diagrams/ARCHITECTURE_DIAGRAMS.md).

## Level 1 — System Context

```text
Developer / Admin ──(HTTPS :8443)──▶ DevSecOps Project Control Plane
                                       │
       ┌───────────────────────────────┼───────────────────────────────┐
       ▼                               ▼                               ▼
GitHub / GitLab APIs           AI Model Providers              Deployment Targets
(Actions, Repos, Webhooks,     (OpenRouter, OpenAI, Gemini,    (OIDC / Health Probes /
 Pull Requests, OIDC JWTs)      Anthropic, DeepSeek, Groq,      Local Delivery Broker)
                                Local Ollama / LM Studio)
```

- **Actors:** Workspace Owners/Admins, Developers, Viewers (via Web Browser SPA or Terminal CLI), and GitHub Actions webhooks.
- **System Goal:** Orchestrate secure software delivery workflows without exposing credentials to untrusted code or letting unapproved changes reach protected branches.

## Level 2 — Container Architecture (Docker Compose Services)

All containers run with read-only / non-root or capability-restricted defaults (`cap_drop: [ALL]` on internal Python services in `compose.yaml`) across five segmented Docker networks:

| Container | Image / Build | Network Membership | Primary Responsibility |
| --- | --- | --- | --- |
| `web` | `nginx:1.28-alpine` + React bundle | `edge`, `services` | TLS termination (`:8443`), SPA hosting, security/CSP headers, proxies `/api/` and `/webhooks/` to `api` |
| `api` | `services/api/Dockerfile` (`uvicorn`) | `services`, `data` | Public HTTP + SSE control plane, RBAC, pipeline CRUD, webhook validation, reconciler lifecycle |
| `vault` | `services/api/Dockerfile` (`vault:app`) | `services` | Sole holder of `VAULT_MASTER_KEY`; seals/unseals secrets under AES-256-GCM AAD bindings |
| `source` | `services/api/Dockerfile` (`source:app`) | `services`, `source-egress` | Brokers GitHub/GitLab APIs, repo detection archives, workflow sync commits, and artifact downloads |
| `remediation-writer` | `services/api/Dockerfile` (`writer:app`) | `services` | Validates patches against pinned Git trees and manages isolated `remediation-*` refs in local bare Git volume |
| `executor` | `services/api/Dockerfile` (`worker_api:app`) | `services`, `data` | Enrolls local fixture workers, manages ephemeral worker/secret leases, ingests worker logs/artifacts |
| `ai-gateway` | `services/api/Dockerfile` (`gateway:app`) | `services`, `model-egress` | Sole container redeeming `AI_VAULT_TOKEN`; enforces SSRF origin rules and forwards structured LLM requests |
| `ai-worker` | `services/api/Dockerfile` (`worker:app`) | `services`, `data` | Asynchronous agent loop consuming `ai_tasks`, querying MCP SQL tools, updating Redis wakeups & RAG vectors |
| `postgres` | `pgvector/pgvector:0.8.2-pg18-bookworm` | `data` (internal only) | Primary ACID store + forced RLS + `ts_rank_cd` FTS + `pgvector` embeddings across 67 tables |
| `redis` | `redis:7.4-alpine` | `data` (internal only) | Auth sliding-window rate limits + real-time Pub/Sub wakeup channels (`WAKE_CHANNEL`) |
| `migrate` | One-shot `services/api/Dockerfile` | `data` | Executes `alembic upgrade head` (`20261210_01`..`15`) cleanly before `api` starts |

Optional profiles: `delivery-broker` (`local-delivery` profile), `worker` (`local-execution` profile), `api-test` (`test` profile).

## Level 3 — Component Architecture

- **Control Plane API (`services/api/devsecops/`):** Modular FastAPI routers divided by bounded context: `routes/` (`auth`, `organizations`), `repositories/` (`connections`, `detection`, `onboarding`, `variables`, `webhooks`, `github_actions`), `pipelines/` (`api`, `github_api`, `github_reconcile`, `github_workflow`, `graph`, `service`, `state`, `oidc`), `scanning/` (`api`, `ingest`, `parsers`, `policy`), `agents/` (`api`, `catalog`, `orchestrator`, `evidence`, `mcp`, `memory`, `embeddings`), `remediation/` (`api`, `proposals`, `governance`, `providers`, `verification`), `releases/`, `deployments/`, and `cli/`.
- **Frontend SPA (`apps/web/src/`):** Lazy-loaded feature modules backed by shared `api.ts` fetch wrapper, `setup-gate.tsx`, `shell.tsx`, and `components/ui/`.

## Level 4 — Internal Mechanics (Transactions, Retries & Concurrency)

- **Tenant Context Binding:** Every API request resolves `Scope` / `ScopedProject`, calls `SET LOCAL app.organization_id` inside the SQLAlchemy transaction (`security.py`), and activates PostgreSQL Row-Level Security automatically.
- **Row-Level Locking:** Project lifecycle updates, approval decisions, and pipeline state transitions use `SELECT ... FOR UPDATE` (`lock_project`, `locked_run`, `lock_workspace_role`) to prevent race conditions.
- **Idempotency & Reconciliation:** Webhook deliveries store provider delivery IDs cleanly in `webhook_deliveries` / `github_app_deliveries`; workflow sync commits inspect existing blob SHAs before pushing; background `github_reconcile.py` reconciles missed webhooks on a 30s tick.

