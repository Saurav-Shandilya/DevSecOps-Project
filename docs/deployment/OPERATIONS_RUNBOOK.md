# Operations Runbook

Routine monitoring, health verification, log inspection, and incident recovery commands for **DevSecOps Project**.

## Health Verification Commands

```bash
# Container states & Docker healthchecks
docker compose ps

# Public HTTPS readiness check
curl -k https://localhost:8443/api/v1/health/ready
curl -k https://localhost:8443/api/v1/health/live

# Internal microservice healthchecks (via Compose network)
docker compose exec -T api curl -fsS http://vault:8001/health
docker compose exec -T api curl -fsS http://source:8002/health
docker compose exec -T api curl -fsS http://ai-gateway:8005/health
```

## Viewing Logs by Domain

```bash
# Web + Nginx access/CSP/proxy errors
docker compose logs -n 100 web

# Control plane + GitHub webhook/reconciler activity
docker compose logs -f api

# Multi-agent AI tasks & model gateway calls
docker compose logs -f ai-worker ai-gateway

# Secret sealing / webhook signature errors
docker compose logs -n 100 vault
```

## Safe Container Restart & Upgrade Sequence

```bash
git pull --ff-only origin main
docker compose up -d --build --wait
docker compose ps
docker image prune -f
```

## Emergency Incident Response

- **Suspected Compromised Integration Token or Secret:** Revoke immediately in Project Variables (`POST .../variables/{name}/versions/{id}/revoke`) or delete Connection (`DELETE /connections/{id}`), then rotate upstream on GitHub/GitLab/AI provider.
- **Runaway AI Spend / Infinite Loop:** Disable the active `ai_model_providers` profile in AI Settings or cancel queued/active investigations cleanly via API (`POST /investigations/{id}/cancel`).

