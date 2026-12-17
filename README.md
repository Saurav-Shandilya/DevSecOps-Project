# Agentic DevSecOps Platform

Import GitHub and GitLab repositories, detect project structure, configure build commands and scoped variables, and execute versioned build-and-test pipelines. The interface records live logs, test results, and local artifacts. Security scans and deployment stages show their scheduled availability.

## Run locally

Requires Docker Engine with Compose v2 and OpenSSL. The setup command generates independent database passwords and a localhost TLS certificate on first run. It preserves existing configuration when run again.

```bash
./infra/scripts/setup-dev.sh
docker compose up --build --wait
```

On Windows PowerShell (with Docker Desktop and Git for Windows or OpenSSL installed):

```powershell
.\infra\scripts\setup-dev.ps1
docker compose up --build --wait
```

Open [the dashboard](https://localhost:8443). The local certificate is self-signed. Verify that your browser is using the development certificate at `infra/nginx/certs/localhost.crt` and trust it for local development or add a site-specific exception.

| URL | Purpose |
| --- | --- |
| [https://localhost:8443/](https://localhost:8443/) | Registration, login, and workspace dashboard |
| [https://localhost:8443/api/v1/health/live](https://localhost:8443/api/v1/health/live) | API process health |
| [https://localhost:8443/api/v1/health/ready](https://localhost:8443/api/v1/health/ready) | PostgreSQL schema and Redis readiness |
| [https://localhost:8443/api/v1/openapi.json](https://localhost:8443/api/v1/openapi.json) | Implemented API contract |

```bash
curl --fail --cacert infra/nginx/certs/localhost.crt https://localhost:8443/api/v1/health/ready
docker compose ps
docker compose down
```

The Compose database volume persists across ordinary shutdown and restart. The API, Redis, and PostgreSQL have no published host ports. The web edge binds to localhost.

## Terminal Control Plane (CLI + Interactive TUI)

Manage workspaces, repositories, pipeline launches, live stage progress graphs, logs, AI root-cause investigations, security findings, remediation diffs/approvals, and releases directly from the terminal.

```powershell
# Interactive terminal control plane (PowerShell; runs locally with Python or via Compose 'api' container)
.\devsecops-cli.ps1

# Scriptable commands
.\devsecops-cli.ps1 health
.\devsecops-cli.ps1 runs list
.\devsecops-cli.ps1 runs watch <run_id>
.\devsecops-cli.ps1 logs <run_id> --level error --follow
.\devsecops-cli.ps1 ai analyze --run <run_id>
.\devsecops-cli.ps1 remediation launch --run <run_id>
```

## Run the synthetic demonstration

The worker also requires Git and Python 3.12 or later. Pull the runtime images before starting the network-disabled jobs.

```bash
docker pull node:22-bookworm-slim
docker pull python:3.12-slim-bookworm
docker pull golang:1.24-bookworm
./infra/scripts/run-fixture-worker.sh
```

On Windows PowerShell:

```powershell
.\infra\scripts\run-fixture-worker.ps1
```

Create a workspace and open **Import & deploy → Try a synthetic repository**. Choose **Node build and tests**, analyze the commit, and approve its build settings. In **Variables**, select **Testing** and choose **Skip variables and save**. Validate and save the graph, review its execution policy, confirm the empty environment, and select **Start DevSecOps Pipeline**. Logs, Test results, and Artifacts display the recorded evidence. The catalog also includes intentional build and test failures.

```bash
python3 examples/phase3/verify_execution.py --destination docs/evidence/phase3
```

Authorized provider repositories require a dedicated disposable runner with [gVisor registered as `runsc`](https://gvisor.dev/docs/user_guide/quick_start/docker/). Provision `GVISOR_WORKER_TOKEN` on the broker and pass the enrollment value privately as `DEVSECOPS_WORKER_ENROLLMENT` on the runner. Preload the approved runtime images and dependencies, then run `python3 services/worker/runner.py --profile gvisor --url https://<private-broker-origin> --ca <trusted-ca.pem>`. The standard Docker fixture profile is restricted to the bundled synthetic catalog.

## Configuration

[.env.example](.env.example) lists the settings. The setup script writes `.env` with restricted file permissions. Keep the generated values private. `POSTGRES_PASSWORD` is the development database owner password for provisioning and migrations. `DB_APP_PASSWORD` is for the restricted API database role, and Compose derives `DATABASE_URL` and `MIGRATION_DATABASE_URL` from those values. `REDIS_URL` is on the private data network. Set both `PUBLIC_ORIGIN` and `DEV_HTTPS_PORT` if using a different HTTPS port. Session expiry and failed authentication limits are configurable.

Changes to database passwords after initial provisioning also require rotating the corresponding database roles. Phase 2 also generates separate service identities and `VAULT_MASTER_KEY`. Preserve that wrapping key when restoring the PostgreSQL data that references it. Application dotenv values are managed through the workspace UI. See [REPOSITORIES.md](REPOSITORIES.md) to enroll private providers and configure a public callback.

## Verify

```bash
docker compose --profile test run --build --rm api-test
docker compose --profile test run --rm api-test ruff check --no-cache services/api migrations
docker compose run --rm --no-deps migrate alembic current
docker compose run --rm --no-deps migrate alembic check
cd apps/web
npm ci
npm run lint
npm test
npm run build
npx playwright install --only-shell chromium
npm run test:e2e
```

For browser testing use the running HTTPS Compose stack. Tests create synthetic workspaces and accounts in the selected development database. Use a dedicated Compose project or test environment when preserving a work database matters. See [TESTING.md](TESTING.md) for screenshots and verification details.

From `apps/web`, run `DEVSECOPS_LIVE_PROVIDER=1 DEVSECOPS_LIVE_WORKER=1 npm run test:e2e` (in PowerShell: `$env:DEVSECOPS_LIVE_PROVIDER='1'; $env:DEVSECOPS_LIVE_WORKER='1'; npm run test:e2e`) to include live public repository import and actual fixture execution. Start the fixture worker before enabling its browser tests. Default CI includes fixture-based backend tests and the browser foundation suite.

## Project documentation

| Document | Coverage |
| --- | --- |
| [PLAN.md](PLAN.md) | Phase sequence, acceptance criteria, external dependencies, and approval gates |
| [ARCHITECTURE.md](ARCHITECTURE.md) | Module boundaries, trust domains, onboarding, and deployment lifecycle |
| [DATABASE.md](DATABASE.md) | Logical schema, immutable history, and tenant isolation |
| [API.md](API.md) | REST, event streams, and worker contracts |
| [DESIGN_SYSTEM.md](DESIGN_SYSTEM.md) | Light-first UI, navigation, wizard, and accessibility |
| [REPOSITORIES.md](REPOSITORIES.md) | GitHub App, GitLab token, and webhook setup |
| [SECURITY.md](SECURITY.md) | Authorization, secrets management, runner isolation, and threat controls |
| [PIPELINE.md](PIPELINE.md) | DAG, CI export, stage behavior, and release gates |
| [AI_AGENTS.md](AI_AGENTS.md) | Agent roles, evidence, memory, and remediation |
| [DEPLOYMENT.md](DEPLOYMENT.md) | Deployment adapters, enrollment, verification and rollback |
| [TESTING.md](TESTING.md) | Test coverage and private demonstration |
| [CHANGELOG.md](CHANGELOG.md) | Planned and delivered changes |
| [AGENTS.md](AGENTS.md) | Repository working agreement and phase review rules |

## Run security scanners

The scanner runtime, advisory databases, synthetic security repository, and offline subject admission are documented in [SCANNERS.md](SCANNERS.md).

## AI investigations

See [Agent orchestration and local verification](AI_AGENTS.md). Connect a hosted AI provider API key (Gemini, OpenAI, Anthropic, Groq, DeepSeek, OpenRouter, or a custom OpenAI-compatible endpoint) during workspace setup. The core pipeline and security workflows work with AI disabled.

## Private remediation

Run `./infra/scripts/setup-dev.sh` (or `.\infra\scripts\setup-dev.ps1` on Windows) to provision the private writer token and bring up the Compose application including `remediation-writer`. Start the isolated fixture worker and configure an AI provider. The phase report describes the demonstration commands, actual acceptance evidence and external qualifications. [Phase 6 report](docs/phase6-remediation.md)

## GitHub Actions and AI providers

Connect a GitHub App through workspace repository settings, import a repository, and save the detected build and pipeline configuration. Use **Managed GitHub workflow** in the builder to preview, download, approve and synchronize `.github/workflows/devsecops.yml`. Merge the workflow pull request and refresh the selected source revision before dispatch. The execution dashboard shows GitHub job status and collected evidence. Keep the local execution option for fixture and approved isolated runs.

AI is optional. Use **Settings → AI Providers** to add a model, verify structured responses and select default and agent-specific routing. Configure hosted project sharing explicitly when required. [Setup and current verification](docs/github-actions-byo-report.md)
