# Quick Start Guide

Get **DevSecOps Project** running locally with all 10 runtime services, PostgreSQL 18 + pgvector 0.8.2, Redis 7.4, and Nginx TLS in minutes.

## System Requirements

- **OS:** Linux, macOS, or Windows 10/11 (with WSL 2)
- **Containers:** Docker Engine + Docker Compose v2 (Docker Desktop on Windows/macOS)
- **Tools:** `git`, `openssl` (included with Git for Windows, macOS, and Linux), `curl`
- **Resources:** `4 GB+` available RAM (`8 GB` recommended for concurrent container builds and scanner tests)

## Step 1: Clone the Repository

```bash
git clone https://github.com/Saurav-Shandilya/DevSecOps-Project.git
cd DevSecOps-Project
```

## Step 2: Generate Secrets & Development TLS Certificate

Run the setup script matching your shell. Both scripts create `.env` from `.env.example`, generate cryptographic random hex tokens for all 13 database passwords and internal service tokens, and issue a 90-day self-signed certificate under `infra/nginx/certs/`.

**Linux / macOS / WSL:**
```bash
./infra/scripts/setup-dev.sh
```

**Windows (PowerShell):**
```powershell
.\infra\scripts\setup-dev.ps1
```

## Step 3: Build & Boot the Stack

```bash
docker compose up --build --wait
```

Compose automatically executes:
1. `postgres` (`pgvector/pgvector:0.8.2-pg18-bookworm`) and `redis` (`redis:7.4-alpine`)
2. `migrate` (one-shot Alembic migration up to `20261210_15`)
3. Internal trust services: `vault`, `source`, `remediation-writer`, `ai-gateway`, `ai-worker`, `executor`
4. Public edge services: `api` (port `8000` internal) and `web` (Nginx TLS on host port `8443`)

## Step 4: Verify Health & Open the UI

```bash
docker compose ps
curl -k https://localhost:8443/api/v1/health/ready
```

Expected JSON output:
```json
{"status":"available"}
```

Open **https://localhost:8443** in your browser (accept the self-signed certificate warning for localhost), register your first account (minimum 12-character password), create a workspace, and follow the setup wizard to connect **GitHub** and an **AI Provider**.

## Step 5: Optional CLI & Logs

- **Launch Interactive Terminal Control Plane:**
  - Linux/macOS: `./devsecops-cli`
  - Windows PowerShell: `.\devsecops-cli.ps1`
- **Inspect Service Logs:**
  ```bash
  docker compose logs -f api ai-worker source vault
  ```
- **Stop Services (Keep Data):**
  ```bash
  docker compose down
  ```
- **Clean Reset (Wipes Postgres & Git Remediation Volumes):**
  ```bash
  docker compose down -v --remove-orphans
  ```

