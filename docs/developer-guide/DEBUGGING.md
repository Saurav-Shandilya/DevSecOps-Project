# Debugging Guide

Practical diagnostics for inspecting FastAPI errors, GitHub Actions reconciliation, AI worker loops, and frontend bundle issues.

## Backend API & Reconciliation Debugging

- **Inspect Live Logs:** `docker compose logs -f api ai-worker source vault`
- **Check Database Schema & RLS Context:**
  ```bash
  docker compose exec postgres psql -U devsecops -d devsecops -c "SELECT version_num FROM alembic_version;"
  ```
- **Verify GitHub Execution Reconciliation State:**
  ```bash
  docker compose exec postgres psql -U devsecops -d devsecops -c "SELECT id, github_run_id, status, conclusion, logs_backfilled FROM github_executions ORDER BY created_at DESC LIMIT 10;"
  ```
- **Inspect Failing AI Tasks:**
  ```bash
  docker compose exec postgres psql -U devsecops -d devsecops -c "SELECT id, agent, status, error FROM ai_tasks ORDER BY created_at DESC LIMIT 10;"
  ```

## Frontend & Edge Debugging

- **Check Nginx Proxy & CSP Logs:** `docker compose logs -n 100 web`
- **Inspect Strict TypeScript & Hooks Issues Locally:** `cd apps/web && npm run check && npm run lint`
- **Test Terminal Control Plane Directly Against Stack:**
  - Linux/macOS: `./devsecops-cli --origin https://localhost:8443 --insecure`
  - Windows: `.\devsecops-cli.ps1 --origin https://localhost:8443 --insecure`

