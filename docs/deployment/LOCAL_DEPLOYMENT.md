# Local Deployment Guide

Run the full 10-container **DevSecOps Project** stack on a developer workstation or local Linux host for development, evaluation, or offline fixture testing.

## Default Compose Stack Topology

Running `docker compose up --build --wait` boots:
- **Edge Proxy & SPA (`web`):** Exposed on `https://localhost:8443` (port `8443` -> Nginx `8443`).
- **Databases (`postgres`, `redis`):** Internal only (`postgres_data` named volume preserves data across restarts).
- **Control Plane (`api`, `vault`, `source`, `remediation-writer`, `executor`, `ai-gateway`, `ai-worker`):** Internal `services` network.
- **One-Shot Init (`migrate`):** Automatically applies Alembic migrations cleanly prior to `api` readiness.

## Running Optional Local Execution Fixtures (`local-execution`)

To execute the Phase 3–6 synthetic fixture catalog offline (testing real `Semgrep`, `Bandit`, `Gosec`, `Gitleaks`, `Trivy`, `Grype`, `Hadolint`, `Syft`, and `OWASP ZAP` execution inside hardened worker sandboxes):

1. Start main stack: `docker compose up --build --wait`
2. Refresh offline vulnerability databases if needed:
   - `./infra/scripts/update-scanner-databases.sh` *(Linux/macOS)*
   - `.\infra\scripts\update-scanner-databases.ps1` *(Windows)*
3. Launch fixture worker:
   - `./infra/scripts/run-fixture-worker.sh` *(Linux/macOS)*
   - `.\infra\scripts\run-fixture-worker.ps1` *(Windows)*

## Common Local Operations

```bash
# Check container health
docker compose ps

# Run pytest integration suite against real PostgreSQL
docker compose --profile test run --rm api-test pytest -q

# Rebuild single service after code edit
docker compose up -d --build api web
```

