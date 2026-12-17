# Complete API Reference — DevSecOps Project

All public endpoints are served under `/api/v1` (except `/webhooks/...` ingress) behind Nginx TLS (`:8443`) using cookie sessions + CSRF tokens for mutations, returning RFC-style `Problem` JSON error envelopes on failures.

Interactive OpenAPI documentation is available from a running stack or inspectable against FastAPI router specs in `services/api/devsecops/`.

## 1. Health & Identity (`/api/v1`)

| Method | Path | Auth / Scope | Purpose |
| --- | --- | --- | --- |
| `GET` | `/api/v1/health/live` | Public | Liveness probe |
| `GET` | `/api/v1/health/ready` | Public | Database readiness check (`{"status":"available"}`) |
| `POST` | `/api/v1/auth/register` | Public (rate-limited) | Register user account (`Argon2id`) & start cookie session |
| `POST` | `/api/v1/auth/login` | Public (rate-limited) | Authenticate user & issue cookie session |
| `POST` | `/api/v1/auth/logout` | Session + CSRF | Revoke active cookie session |
| `GET` | `/api/v1/me` | Session | Return authenticated user, CSRF token, & workspace list |
| `PATCH` | `/api/v1/me` | Session + CSRF | Update display profile fields |
| `PATCH` | `/api/v1/me/preferences` | Session + CSRF | Persist light/dark theme preference |

## 2. Workspaces & Team (`/api/v1/organizations`)

- `GET /organizations` — List user's workspaces
- `POST /organizations` — Create new workspace (`owner` membership assigned)
- `GET /organizations/{org_id}` / `PATCH /organizations/{org_id}` — Read or rename workspace
- `GET /organizations/{org_id}/memberships` · `PATCH /memberships/{user_id}` · `DELETE /memberships/{user_id}` — Team RBAC management
- `GET /organizations/{org_id}/invitations` · `POST /invitations` · `DELETE /invitations/{id}` · `POST /invitations/accept` — Email-bound workspace invitations

## 3. Repository Connections, Detection & Variables (`/api/v1/organizations/{org_id}`)

- **Connections & Search:**
  - `GET /connections` · `POST /connections` · `POST /connections/{id}/verify` · `DELETE /connections/{id}` · `PUT /connections/{id}/webhook-secret`
  - `GET /repository-search` · `GET /repository-branches` · `GET /repository-branch`
- **Project Onboarding (`/projects/{project_id}`):**
  - `GET /onboarding` · `PUT /onboarding/repository` · `GET /repository/commits`
  - `POST /onboarding/detect` · `PUT /onboarding/build` · `GET /environments` · `POST /onboarding/publish`
  - `GET /configuration-versions` · `GET / PUT /access` · `GET /activity` · `PUT /lifecycle`
- **Masked Variables (`/projects/{project_id}/environments/{environment}`):**
  - `GET /variables` · `PUT /variables/{name}` · `GET /variables/{name}/versions`
  - `POST /variables/{name}/delete` · `POST /variables/{name}/versions/{version_id}/revoke`
  - `POST /variable-import/validate` · `POST /variable-import/apply` · `GET /secret-audit-log`
- **Webhooks:**
  - `GET /projects/{project_id}/webhooks` · `POST /.../webhooks` · `POST /.../webhooks/{id}/register` · `DELETE /.../webhooks/{id}` · `GET /.../webhook-deliveries`
  - **Public Ingress:** `POST /webhooks/github` · `POST /webhooks/gitlab`

## 4. Pipelines, Executions & GitHub Actions (`/api/v1/organizations/{org_id}`)

- **Canonical Graph (`/projects/{project_id}`):**
  - `POST /pipeline/preview` · `POST /pipeline/versions` · `GET /pipeline/versions` · `GET /pipeline/catalog`
  - `POST /pipeline/validate` · `POST /pipeline/recommend` · `POST /pipeline/export` · `GET / PUT /pipeline/policy`
- **Executions & Telemetry:**
  - `GET /executions` *(workspace)* · `GET /execution-metrics` · `GET /execution-fixtures` · `POST /execution-fixtures/{key}/import`
  - `POST /projects/{project_id}/executions` · `GET /.../executions` · `GET /.../executions/compare` · `GET /.../executions/{run_id}` · `POST /.../executions/{run_id}/{action}`
  - `GET /.../executions/{run_id}/logs` · `GET /.../logs/download` · `GET /.../results` · `GET /.../artifacts/{artifact_id}` · `GET /.../events` · `GET /.../stream` *(SSE)*
- **GitHub Actions Sync (`/projects/{project_id}/pipeline/github`):**
  - `GET /workflows` · `GET /workflows/{revision_id}` · `POST /workflows` · `POST /workflows/{revision_id}/synchronize` · `POST /workflows/{revision_id}/check`
  - `PUT /provider` · `GET / POST /variables/{env}` · `DELETE /variables/{env}/{name}` · `GET /environments/{env}`

## 5. Security Center (`/api/v1/organizations/{org_id}`)

- `GET /security/overview` · `GET /security/findings` · `GET /security/findings/{finding_id}`
- `GET /security/reports` · `GET /security/reports/{report_id}` · `GET /security/reports/{report_id}/download`
- `GET / PUT /security/policy`
- `POST /projects/{project_id}/security/findings/{finding_id}/review` · `GET /projects/{project_id}/executions/{run_id}/security`

## 6. Multi-Agent AI, MCP & RAG Memory (`/api/v1/organizations/{org_id}`)

- **Settings, Catalog & Routing (`/ai` & `/projects/{project_id}/ai`):**
  - `GET / PUT /ai/settings` · `POST /ai/settings/probe` · `GET /ai/overview` · `GET /ai/usage` · `PUT /ai/embedding`
  - `GET / POST /ai/providers` · `PUT / DELETE /ai/providers/{provider_id}` · `POST /ai/providers/{provider_id}/discover` · `POST /ai/providers/{provider_id}/probe`
  - `PUT /ai/routing` · `GET / PUT /projects/{project_id}/ai/sharing`
- **Investigations, Memory & MCP (`/projects/{project_id}/ai`):**
  - `GET / POST /investigations` · `GET /investigations/{id}` · `POST /.../decision` · `POST /.../cancel` · `GET /.../evidence` · `GET /.../events` · `GET /.../stream` *(SSE)*
  - `GET /conversations` · `GET / POST /memory` · `GET /memory/search` · `DELETE /memory/{doc_id}` · `PUT /memory/{doc_id}/retention`
  - `POST /mcp` *(JSON-RPC 2.0 Streamable HTTP MCP Server)*

## 7. Remediation & Approvals (`/api/v1/organizations/{org_id}`)

- `GET /remediation/overview` · `GET /remediation/proposals` · `GET /remediation/approvals`
- `/projects/{project_id}/remediation`:
  - `POST /proposals` · `GET /proposals/{id}` · `POST /proposals/{id}/sync-pr` · `GET /proposals/{id}/patch` · `GET /proposals/{id}/comparison` · `POST /proposals/{id}/cancel`
  - `GET /approvals/{id}` · `PUT /approvals/{id}/reviewer` · `POST /approvals/{id}/decisions` · `POST /approvals/{id}/apply`
  - `GET / PUT /policy` · `GET / POST /findings/{finding_id}/reviews`

## 8. Releases & Deployments (`/api/v1/organizations/{org_id}`)

- `GET /releases` *(workspace)* · `GET / POST /projects/{project_id}/releases` · `GET /.../releases/{release_id}`
- `GET /deployments` · `GET /deployment-metrics` · `GET / POST /projects/{project_id}/deployment-targets`
- `POST /deployments/github/...` *(OIDC GitHub Deployment endpoints)*

## 9. Internal Service Broker Endpoints (Non-Public)

- **`vault`:** `/health`, `/v1/seal`, `/v1/source-credential`, `/v1/verify-webhook`, `/v1/source-webhook-key`, `/v1/execution-values`, `/v1/ai-provider-key`, `/v1/github-variable`
- **`source`:** `/health`, `/v1/repository`, `/v1/archive`, `/v1/github-actions`
- **`ai-gateway`:** `/health`, `/v1/generate`, `/v1/probe`, `/v1/embed`, `/v1/discover-models`, `/v1/probe-model`, `/v1/embed-model`
- **`remediation-writer`:** `/health`, `/v1/validate`, `/v1/apply`, `/v1/archive`
- **`executor`:** `/worker/v1/health`, `/register`, `/{key}/claim`, `/heartbeat`, `/source`, `/variables`, `/logs`, `/finish`
- **`delivery-broker`:** `/health`, `/delivery-worker/v1/claim`, `/begin`, `/report`

