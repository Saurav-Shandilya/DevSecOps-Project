# Environment Setup Reference

All configuration in **DevSecOps Project** flows from `.env` (gitignored) initialized from [.env.example](../../.env.example). Every secret variable uses separate service scoping so no single container holds global credentials.

## `.env.example` Variable Reference

| Variable | Required | Default / Format | Consuming Services | Purpose |
| --- | --- | --- | --- | --- |
| `POSTGRES_PASSWORD` | Yes | Generated 64-hex | `postgres`, `migrate` | Superuser password (`devsecops` DB owner) |
| `DB_APP_PASSWORD` | Yes | Generated 64-hex | `api`, `migrate`, `10-runtime-role.sh` | Non-owner runtime DB role subject to forced PostgreSQL RLS |
| `EXECUTION_DB_PASSWORD` | Yes | Generated 64-hex | `executor`, `migrate` | Dedicated role for execution worker broker (`executor` DB access) |
| `AI_DB_PASSWORD` | Yes | Generated 64-hex | `ai-worker`, `migrate` | Dedicated role for async AI task worker (`ai_tasks`, `ai_documents`) |
| `VAULT_MASTER_KEY` | Yes | Generated 64-hex (32-byte AES key) | `vault` | Root AES-256-GCM key used with HKDF-SHA256 / AAD bindings |
| `INTERNAL_TOKEN` | Yes | Generated 64-hex | `api`, `source` | Authenticates internal `api -> source` RPC calls |
| `SOURCE_VAULT_TOKEN` | Yes | Generated 64-hex | `source`, `vault` | Authenticates `source -> vault` integration credential redemption |
| `EXECUTION_SOURCE_TOKEN` | Yes | Generated 64-hex | `executor`, `source` | Authenticates execution broker source snapshot requests |
| `EXECUTION_VAULT_TOKEN` | Yes | Generated 64-hex | `executor`, `vault` | Authenticates execution broker environment secret lease redemption |
| `FIXTURE_WORKER_TOKEN` | Yes | Generated 64-hex | `executor`, local `worker` | Authenticates local fixture worker enrollment (`/worker/v1/register`) |
| `AI_GATEWAY_TOKEN` | Yes | Generated 64-hex | `api`, `ai-worker`, `ai-gateway` | Authenticates inference/probe/embedding requests to `ai-gateway` |
| `AI_VAULT_TOKEN` | Yes | Generated 64-hex | `ai-gateway`, `vault` | Exclusively lets `ai-gateway` redeem AI provider API keys from `vault` |
| `REMEDIATION_TOKEN` | Yes | Generated 64-hex | `api`, `remediation-writer` | Authenticates `api -> remediation-writer` Git diff validation/apply RPCs |
| `PUBLIC_ORIGIN` | Yes | `https://localhost:8443` | `api` | Strict HTTPS origin (no trailing slash) used for cookies, redirects, and OIDC fallback audience |
| `WEBHOOK_PUBLIC_ORIGIN` | Optional | Empty or `https://<host>:8443` | `api` (`webhooks.py`) | Enables external GitHub/GitLab webhook registration URLs when publicly reachable |
| `GITHUB_OIDC_AUDIENCE` | Optional | Falls back to `PUBLIC_ORIGIN` | `api` (`oidc.py`) | Expected `aud` claim verified in GitHub Actions OIDC JWT tokens |
| `AI_APPROVED_ORIGINS` | Optional | Empty CSV | `ai-gateway` | Comma-separated extra HTTPS origins permitted for `compatible` / `azure-openai` providers |
| `AI_LOCAL_MODEL_ORIGINS` | Optional | `http://host.docker.internal:11434` | `ai-gateway` | Comma-separated HTTP/HTTPS origins permitted for `ollama`, `lm-studio`, or local `compatible` models |
| `AI_OLLAMA_ORIGIN` | Optional | `http://ollama:11434` | `ai-gateway` | Fallback default Ollama origin when endpoint is omitted |
| `AI_QUEUE_DATABASE_URL` | Compose-set | Postgres DSN | `ai-worker` | Explicit DSN for async investigation worker |
| `MIGRATION_DATABASE_URL` | Compose-set | Postgres DSN | `migrate` | Alembic migration connection string |
| `DELIVERY_ENABLED` | Optional | `0` (`1` enables remote broker claim flow) | `api`, `delivery-broker` | Enables `delivery-broker` claim polling for `local-delivery` profile |
| `DELIVERY_QUEUE_DATABASE_URL` | Optional | Postgres DSN | `delivery-broker` | Queue connection string when running `delivery-broker` |
| `DELIVERY_WORKER_TARGETS` | Optional | Comma-separated UUIDs | `delivery-broker` | Target UUID allowlist for local delivery broker |
| `DELIVERY_WORKER_TOKEN` | Optional | Secret token | `services/delivery/worker.py` | Auth header for standalone delivery worker daemon |

## Production Origin Configuration Example

When hosting on AWS EC2 behind HTTPS (`https://3.108.172.154:8443` or custom domain `https://devsecops.example.com`):

```dotenv
PUBLIC_ORIGIN=https://devsecops.example.com
WEBHOOK_PUBLIC_ORIGIN=https://devsecops.example.com
AI_APPROVED_ORIGINS=https://openrouter.ai
```

> **Validation Rule:** `PUBLIC_ORIGIN` is validated by Pydantic at API startup (`config.py:20-26`) and **must** start with `https://` and have **no** trailing slash, path, query string, or fragment.

