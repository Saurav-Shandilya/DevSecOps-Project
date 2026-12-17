# Deployment Guide — DevSecOps Project

This guide summarizes local container deployment, Windows/WSL2 support, AWS EC2 production hosting, CI/CD automation, TLS setup, and operational health checks. For full step-by-step runbooks, see:

- [docs/deployment/LOCAL_DEPLOYMENT.md](docs/deployment/LOCAL_DEPLOYMENT.md)
- [docs/deployment/AWS_DEPLOYMENT.md](docs/deployment/AWS_DEPLOYMENT.md)
- [docs/deployment/DOCKER_DEPLOYMENT.md](docs/deployment/DOCKER_DEPLOYMENT.md)
- [docs/deployment/HTTPS_CONFIGURATION.md](docs/deployment/HTTPS_CONFIGURATION.md)
- [docs/deployment/OPERATIONS_RUNBOOK.md](docs/deployment/OPERATIONS_RUNBOOK.md)

## Local Docker Compose Deployment

1. Prepare environment secrets and development TLS certificates:
   - **Linux / macOS / WSL2:** `./infra/scripts/setup-dev.sh`
   - **Windows PowerShell:** `.\infra\scripts\setup-dev.ps1`
2. Configure optional environment overrides in `.env` (see `.env.example` and [docs/getting-started/ENVIRONMENT_SETUP.md](docs/getting-started/ENVIRONMENT_SETUP.md)):
   - `PUBLIC_ORIGIN=https://localhost:8443` (or your EC2 / custom domain HTTPS origin)
   - `WEBHOOK_PUBLIC_ORIGIN` (HTTPS origin reachable by GitHub/GitLab webhooks)
   - `AI_APPROVED_ORIGINS` (extra approved HTTPS origins for `compatible` / `azure-openai` providers)
   - `AI_LOCAL_MODEL_ORIGINS` (approved local model host endpoints, e.g., `http://host.docker.internal:11434`)
3. Start all 10 runtime containers and run Alembic migrations:
   ```bash
   docker compose up --build --wait
   ```
4. Verify readiness and access the UI:
   - URL: `https://localhost:8443`
   - Health check: `curl -k https://localhost:8443/api/v1/health/ready`
5. Optional profiles:
   - **Fixture execution worker (`local-execution`):** builds and runs fixture verification containers:
     - Linux/macOS: `./infra/scripts/run-fixture-worker.sh`
     - Windows PowerShell: `.\infra\scripts\run-fixture-worker.ps1`
   - **Delivery broker (`local-delivery`):** `docker compose --profile local-delivery up -d delivery-broker`
   - **Test runner (`test`):** `docker compose --profile test run --rm api-test pytest -q`

> **Note on AI Providers:** The built-in `ollama` service was removed from `compose.yaml`. Connect hosted providers (OpenRouter, OpenAI, Gemini, Anthropic, DeepSeek, Groq) or an external local instance (`http://host.docker.internal:11434` / `AI_LOCAL_MODEL_ORIGINS`) through **Workspace -> AI Agents -> AI Settings**.

## Windows Execution Notes

- Install **Docker Desktop for Windows** with the **WSL 2 backend** enabled so named pipes (`//./pipe/dockerDesktopLinuxEngine`) and Linux containers start reliably.
- Run `.\infra\scripts\setup-dev.ps1` inside PowerShell to generate Unix-newline (`LF`) `.env` files and valid RSA X.509 certificates via OpenSSL or .NET cryptography fallback.
- Use `.\devsecops-cli.ps1` to launch the interactive Terminal Control Plane inside the running `api` container.

## AWS EC2 Production Deployment & GitHub Actions CI/CD

The live AWS instance (`https://3.108.172.154:8443/`) is deployed automatically on pushes to `main` via [.github/workflows/deploy-ec2.yml](.github/workflows/deploy-ec2.yml):

1. **Recommended Instance Baseline:** Ubuntu Server (24.04+ LTS), **minimum `t3.medium` (2 vCPU, 4 GB RAM) with 2 GB+ swap** or **`t3.large` (2 vCPU, 8 GB RAM)** for smooth multi-image builds and concurrent AI/scanner container runs, with `30 GB+` GP3 EBS storage.
2. **Security Group Inbound Rules:** Allow `22/tcp` (restricted to operator/CI SSH), `8443/tcp` (or `443/tcp` behind ALB/Caddy), and `80/tcp` if performing ACME HTTP-01 TLS renewal. Keep PostgreSQL (`5432`) and Redis (`6379`) closed to the public internet.
3. **Repository Secrets for CI/CD (`.github/workflows/deploy-ec2.yml`):**
   - `EC2_HOST` — Public IP or DNS name of the EC2 instance
   - `EC2_USER` — SSH user (defaults to `ubuntu`)
   - `EC2_SSH_KEY` — Private SSH deploy key
   - `EC2_APP_DIR` — Target directory on EC2 (defaults to `DevSecOps-Project`)
4. **Verification Gate:** The `ci` job runs `npm ci`, `npm run lint`, `npm test`, `npm run build`, `python -m compileall`, and `ruff check` before SSHing to EC2, pulling `main`, running `docker compose up -d --build --wait`, and probing `https://127.0.0.1:8443/api/v1/health/ready`.
