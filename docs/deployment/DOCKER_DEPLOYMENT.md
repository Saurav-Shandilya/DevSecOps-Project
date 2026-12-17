# Docker Deployment Architecture

This guide documents all containers, Dockerfiles, healthchecks, named volumes, and profiles defined in [compose.yaml](../../compose.yaml).

## Multi-Stage Image Architecture

1. **`apps/web/Dockerfile` (`web` service):**
   - Stage 1 (`node:22-bookworm-slim`): Installs npm lockfile dependencies cleanly (`npm ci`) and runs `npm run build` (`tsc --noEmit && vite build`).
   - Stage 2 (`nginx:1.28-alpine`): Copies static bundle + `infra/nginx/{default.conf,api-proxy.conf}` + certs (`infra/nginx/certs/`), leaving zero Node runtime inside production `web`.
2. **`services/api/Dockerfile` (Shared Python Control Plane Base):**
   - Pulls `actionlint 1.7.12` binary verified by SHA-256 checksum.
   - Installs runtime Python dependencies + builds synthetic fixture archives (`fixtures` & `remediation-seeds`).
   - Runs as dedicated non-root `service` UID `10001`.
   - Powers multiple service targets cleanly via custom Uvicorn/Python commands (`api`, `vault`, `source`, `remediation-writer`, `executor`, `ai-gateway`, `ai-worker`, `migrate`, `delivery-broker`, `api-test`).
3. **`services/worker/Dockerfile.scanners` (`local-execution` profile):**
   - Aggregates pinned binaries (`Gitleaks 8.24.3`, `Trivy 0.67.2`, `Hadolint v2.14.0`, `Syft v1.54.1`, `Grype v0.121.3`, `Gosec 2.22.11`, `Go 1.24`, `Bandit 1.9.2`, `Semgrep 1.145.0`) under non-root UID `65532`.

## Persistent Volumes

| Volume Name | Mounted Container(s) | Purpose |
| --- | --- | --- |
| `postgres_data` | `postgres` (`/var/lib/postgresql`) | Relational tenant ledger, Alembic revisions, audit logs, and pgvector embeddings |
| `remediation_repositories` | `remediation-writer` (`/repository-data`) | Private isolated bare Git repositories for local remediation verification |

## Security Hardening in `compose.yaml`

All internal Python containers apply `cap_drop: [ALL]` and `security_opt: [no-new-privileges:true]` alongside strict healthchecks (`service_healthy` dependencies ensure `migrate` waits for healthy `postgres` before running `alembic upgrade head`, and `api` waits for `migrate` completion).

