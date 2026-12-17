# Backend Architecture

The Python backend (`services/api/devsecops/`) uses **FastAPI 0.166.0**, **SQLAlchemy 2.0.45**, and **Pydantic v2** to expose both the public control plane (`api`) and five specialized internal microservice ASGI applications built from one shared domain codebase.

## Service Entrypoints

| Service | ASGI Module | Exposed Port (Internal) | Purpose |
| --- | --- | --- | --- |
| **Control Plane API** | `devsecops.main:app` | `8000` (proxied by Nginx `/api/`, `/webhooks/`) | Auth, workspaces, onboarding, pipelines, GitHub sync/reconcile, security, AI, remediation, delivery |
| **Secret Vault** | `devsecops.repositories.vault:app` | Internal HTTP (`VAULT_URL`) | AES-256-GCM sealing/unsealing, webhook HMAC/token verification, PyNaCl repo secret sealing |
| **Source Broker** | `devsecops.repositories.source:app` | Internal HTTP (`SOURCE_URL`) | Fetches GitHub/GitLab tarballs, reads pinned files, commits workflows/remediation PRs, dispatches runs |
| **AI Model Gateway** | `devsecops.agents.gateway:app` | Internal HTTP (`AI_GATEWAY_URL`) | Validates LLM endpoints (SSRF guard), redeems `AI_VAULT_TOKEN`, executes structured completions & embeddings |
| **Remediation Git Writer** | `devsecops.remediation.writer:app` | Internal HTTP (`REMEDIATION_URL`) | Deterministic unified diff validation, isolated Git branch apply in bare volume (`/repository-data`) |
| **Execution Worker Broker** | `devsecops.pipelines.worker_api:app` | Internal HTTP (`EXECUTOR_URL`) | Enrolls fixture workers, issues time-bounded leases, validates logs/results/artifacts |
| **AI Investigation Worker** | `python -m devsecops.agents.worker` | Background loop (no HTTP port) | Polls `ai_tasks` (`SKIP LOCKED`), orchestrates agents + MCP tools, indexes `pgvector` embeddings |
| **Delivery Broker** | `devsecops.deployments.broker:app` | Optional (`local-delivery` profile) | Claims authorized delivery jobs and verifies target health checks |

## Inter-Service Authentication (`internal.py`)

Internal HTTP calls use `call(service, path, payload, identity=...)` passing dedicated per-boundary bearer tokens (`INTERNAL_TOKEN`, `SOURCE_VAULT_TOKEN`, `EXECUTION_VAULT_TOKEN`, `AI_VAULT_TOKEN`, `AI_GATEWAY_TOKEN`, `REMEDIATION_TOKEN`) compared with `hmac.compare_digest` on the receiving service via `require_service()`.

## Modular Monolith Microservice Pattern

Deploying multiple isolated containers from one clean codebase (`services/api/`) ensures:
- Shared strict Pydantic schemas (`Contract` with `extra="forbid"`) prevent contract drift across service hops.
- Each container receives **only** the network access, DB role, and secrets its role requires (for example, `api` cannot call external LLMs directly, `ai-gateway` has no DB credentials, and `vault` has zero external internet egress).

