# API contracts

The current OpenAPI document is generated from FastAPI and Pydantic at `/api/v1/openapi.json`. This document also describes later-phase contracts. The web client and CLI share authorization and wire contracts. Version breaking changes at the HTTP or event-schema boundary.

## Conventions

- Public REST prefix is `/api/v1`. Within the route tables, `O` denotes `/organizations/{organization_id}`, `P` denotes `O/projects/{project_id}`, and `E` denotes `P/environments/{environment_id}`.
- Browser requests use secure cookies and CSRF protection on mutations. CLI requests use scoped bearer credentials. Separate session, invitation, OIDC and webhook rate limits apply. Return `404` for inaccessible object identifiers to avoid enumeration. Return `403` for a missing capability on an otherwise visible operation.
- List responses use a stable cursor, `items` and `next_cursor`. Filters and datetime windows are explicitly typed and bounded. Fields and reports use UTC timestamps.
- Mutations of drafts and other mutable settings use `If-Match` and return a new `ETag`. A stale revision returns `412` for a new operation. Run creation and requests with external effects use `Idempotency-Key` scoped to actor/organization/route. After authorization, the same key and input replay the committed response even when the original mutation advanced the revision. A different input with the same key returns `409`. For secret-bearing imports, avoid persisting an ordinary request hash or plaintext echo.
- Use `application/problem+json` with `type`, `title`, `status`, `code`, `correlation_id` and safe field issues. Examples include `required_variable_missing`, `preflight_stale`, `secret_version_revoked`, `approval_required`, `pipeline_cycle`, and `target_unavailable`. A policy or state conflict returns `409`, invalid input `422`, and quota violations `429`. Asynchronous actions return `202` with a status resource and `Location`.

## Identity, projects, and source control

| Method and path | Contract |
| --- | --- |
| `POST /auth/register`, `POST /auth/login`, `POST /auth/logout` | Register and establish or revoke an opaque session. |
| `GET /auth/oidc/{provider}/start`, `GET /auth/oidc/{provider}/callback`, `POST /auth/cli/exchange` | Browser OIDC and one-time authorization handoff for a browser-backed CLI login. Use PKCE and scoped credentials. |
| `GET /me`, `PATCH /me/preferences` | Return current identity/workspace access and persist light or dark preference. |
| `GET/POST /organizations`, `GET/PATCH O`, `GET/PATCH O/memberships`, `GET/POST O/invitations` | Manage workspaces, membership and invitations. Invitation acceptance and revocation use dedicated token and ID actions. |
| `GET/POST O/projects`, `GET/PATCH P`, `POST P/archive`, `GET/PATCH P/memberships` | Project CRUD, project access, and archival. Archived projects reject new pipeline work. |
| `GET/POST O/connections`, `GET /integrations/{provider}/callback`, `DELETE O/connections/{connection_id}` | Initiate provider authorization, record installation or scopes and revoke when authorized. Credential intake stays on protected broker-backed routes. |
| `GET O/connections/{connection_id}/repositories`, `GET .../repositories/{external_id}/branches`, `GET .../repositories/{external_id}/commits` | List only repositories and revisions authorized for the caller under the connection. Nested paths share the full connection prefix. |
| `GET/POST P/repositories`, `GET/PATCH P/repositories/{repository_id}`, `GET/POST P/repositories/{repository_id}/webhooks`, `GET/POST P/triggers` | Bind repos, configure selected refs, manage verified webhooks and trigger subscriptions. |
| `POST /webhooks/{provider}/{receiver_id}` | Verify provider authenticity, timestamp where supported, delivery identity and repo mapping before deduplicating and accepting asynchronous work. |
| `GET O/search`, `GET O/overview`, `GET O/notifications`, `POST O/notifications/{id}/read`, `GET O/audit-logs` | Scope search, aggregates, notifications and audit to authorized resources. |

## Onboarding and configuration

| Method and path | Contract |
| --- | --- |
| `POST O/onboarding-drafts`, `GET/PATCH O/onboarding-drafts/{id}` | Create/resume a draft. Patch allowed fields with a revision precondition. Return step validity, blockers, detection refs and typed settings. A draft may provision an authorized onboarding project/environment before variable writes. |
| `POST O/onboarding-drafts/{id}/detect`, `GET O/onboarding-drafts/{id}/detection/{report_id}` | Submit detection against the selected repo SHA/root and fetch provenance, recommended settings and variable declarations. |
| `POST O/onboarding-drafts/{id}/preflight`, `GET O/onboarding-drafts/{id}/preflight/{check_id}` | Check required variables, DAG, branch, effective policy, deployment target connectivity and identity. Bind result to the reviewed inputs and expiry. |
| `POST O/onboarding-drafts/{id}/start` | Require `If-Match`, `Idempotency-Key`, and the reviewed commit and preflight ID. Atomically publish immutable configuration and pipeline refs, create a run and write the outbox event. Return `run_id`, `configuration_version_id` and scope. |
| `GET/POST P/environments`, `GET/PATCH E`, `GET E/configuration-versions`, `GET E/configuration-versions/{id}` | Maintain environments and read exact configuration metadata and history. Use the configuration preflight and publication flow after onboarding as well. |
| `POST E/configuration-drafts`, `PATCH E/configuration-drafts/{id}`, `POST E/configuration-drafts/{id}/preflight`, `POST E/configuration-drafts/{id}/publish` | Draft changes against the current version, revalidate, and publish a new immutable configuration. Scope patches to permissions for each edited section. |
| `GET E/variables`, `GET E/variables/{id}/versions`, `POST E/variables`, `PATCH/DELETE E/variables/{id}` | Metadata-only reads and write-only create, replace or archive. Edit metadata or value through versioned writes. Check permissions on every version and scope. |
| `POST E/variables/import/validate`, `POST E/variables/import/apply` | Accept pasted dotenv text or multipart upload. Return names and line issues only. Re-submit values with explicit collision resolutions and an expected revision to apply writes atomically. |
| `POST E/variables/{id}/versions/{version_id}/revoke`, `GET E/secret-audit-logs` | Revoke further lease issuance and return scoped audit metadata. Historical snapshots retain version references. |
| `GET/PATCH O/policy`, `GET/PATCH P/policy`, `GET/PATCH P/agent-permissions` | Manage typed policy/permission revisions and show inherited constraints and effective policy. |
| `GET/POST E/targets`, `POST E/targets/{id}/validate`, `GET E/deployment-configurations` | Enroll approved adapters, read target identity, and run expiring connectivity checks using scoped credentials. Target and configuration responses return credential references only where authorized. |
| `GET/POST E/domains`, `POST E/domains/{id}/verify`, `DELETE E/domains/{id}` | Enroll a canonical hostname, verify ownership and TLS, or remove an authorized binding subject to deployment-policy checks. |

The start endpoint reports validation failures by field and step.

```json
{
  "type": "urn:devsecops:problem:configuration-required",
  "title": "Configuration required",
  "status": 422,
  "code": "required_variable_missing",
  "correlation_id": "request-id",
  "issues": [
    {
      "step": "variables",
      "field": "DATABASE_URL",
      "message": "Configure DATABASE_URL for the selected environment."
    }
  ]
}
```

## Runs, reports, remediation, and deployment

| Method and path | Contract |
| --- | --- |
| `GET/POST P/pipelines`, `GET/POST P/pipelines/{id}/versions`, `POST P/pipelines/generate`, `POST P/pipelines/validate` | Generate and version typed DAGs, lint edits and return errors keyed by stage/settings fields. |
| `GET P/pipelines/{id}/versions/{version_id}/export?format=github-actions` or `format=gitlab-ci` | Export YAML or return explicit compatibility errors for unsupported graph semantics. |
| `GET/POST P/runs`, `GET P/runs/{id}`, `POST P/runs/{id}/cancel`, `POST P/runs/{id}/retry`, `POST P/runs/{id}/rerun` | Read or launch runs, cancel, retry eligible stages, and request a new pinned run. Manual executions validate committed configuration and source authorization. |
| `GET P/runs/{id}/logs`, `GET P/runs/{id}/logs/download`, `GET P/runs/{id}/reports`, `GET P/artifacts/{id}/download` | Cursor-based log queries with stage/level/search filters, sanitized export, scoped test/scanner reports, and protected artifact grants. |
| `GET P/findings`, `GET P/findings/{id}`, `POST P/findings/{id}/reviews`, `GET P/findings/export`, `POST P/security-scans` | Filter, search, sort, assign, request risk or false-positive review, export and trigger authorized defensive jobs against a pinned snapshot or image. |
| `GET P/agents`, `GET/POST P/agent-runs`, `GET P/agent-runs/{id}`, `GET/DELETE P/memory/{id}`, `GET P/memory` | List agent metadata, request bounded read-only analysis, view evidence and allowed tool calls, manage memory retention. |
| `POST P/assistant/messages`, `GET P/assistant/messages/{id}/events` | Start scoped analysis and stream sanitized response deltas and evidence over SSE. Emit a validated terminal result or a structured failure. |
| `GET /remediation/proposals`, `POST P/remediation/proposals`, `GET P/remediation/proposals/{id}` | List proposals, request a bounded patch, and review its evidence, expected base, affected files and validation. |
| `GET O/approvals`, `GET O/approvals/{id}`, `POST O/approvals/{id}/decisions` | Read actionable approvals and submit approve/reject with a justification and reviewed digest. This records a decision and schedules revalidated processing when eligible. |
| `GET/POST E/deployments`, `GET E/deployments/{id}`, `POST E/deployments/{id}/rollback` | Start approved publication/rollout from a verified release and snapshot, see health and verified URL, and request rollback from known-good history. |

## Realtime and worker ingress

- `WS P/runs/{run_id}/events?after={seq}` streams typed run, stage, attempt, log cursor, approval and artifact events. Each event carries `schema_version`, `seq`, `type`, `run_id`, `occurred_at` and a scoped `data` envelope. A bounded log event may include sanitized lines. Gaps can be filled through cursor-based REST. Organization event subscriptions use `WS O/events` and per-event access checks. Enforce Origin checks and cookie authentication for browsers. CLI clients authenticate with scoped authorization headers. Reauthorize long-lived subscriptions and close on revocation. Expired cursors trigger a defined snapshot plus resume flow.
- A private versioned worker protocol supports job polling/claim, heartbeat, attempt logs, artifact registration and completion. Authenticate via scoped workload identity and a fencing token. Each attempt payload pins job, tenant/project/run scope, SHA, adapter, image/tool digest, resource and network profile, upload bounds, deadline and any lease reference. No secret plaintext in the job. Stale fencing tokens fail, duplicate chunk submissions replay safely, and durable state drives WebSocket fanout.
- The broker accepts lease redemption only on a private, separate identity path. The public and worker read interfaces have no secret retrieval contract.

CLI command groups map to these contracts for login, project create, repo connect, pipeline generate/run/status, logs follow, security scan, findings list, remediation list, and deployment status. Exit codes distinguish request usage, authorization, network errors, policy failures and failed executions.

## Phase 1 endpoints

Phase 1 implements password registration, login and logout, `GET/PATCH /me`, preference writes, workspace creation/rename, membership role changes/removal, invitation creation/revocation, and `POST /invitations/accept`. It also implements project list/create/detail, workspace overview/search, and administrator audit history. The invitation code is returned once on generation, shared out of band, and accepted only by an authenticated account with the matching address. The profile response supplies a session-bound CSRF token for mutations.

Foundation list replies are arrays. Projects, pending invitations and audit history expose up to 100 recent rows, with smaller overview and search limits. The shared cursor envelope in the proposed contract remains pending. Organization names are editable and workspace keys are stable. Project records contain a name and description. Repository import, project archive, OAuth/OIDC and CLI login are future capabilities. The browser security model uses the single configured HTTPS origin and a Secure HttpOnly cookie.

## Phase 2 endpoint surface

All workspace and project operations use the existing session, CSRF, and authorization boundary. New search endpoints page using provider page numbers. Workspace repository and configuration history lists return opaque record cursors. Phase 1 list responses keep their existing shapes. For implemented variable endpoints, E is keyed by the environment name such as testing.

| Method and path | Behavior |
| --- | --- |
| `GET/POST O/connections`, `POST O/connections/{id}/verify`, `DELETE O/connections/{id}` | List metadata, enroll and verify a GitHub App or GitLab token, recheck credentials, or disconnect and revoke platform access. |
| `GET O/repository-search`, `GET O/repository-branches`, `GET O/repository-branch`, `GET O/repositories` | Search public or connection-scoped repositories, list branches, resolve one exact branch independently of pagination, and list authorized workspace repository links. |
| `POST O/onboarding-drafts`, `GET P/onboarding`, `PUT P/onboarding/repository`, `POST P/onboarding/detect`, `PUT P/onboarding/build` | Create and resume a draft, pin a branch/commit and root, run static detection, and save typed build settings. |
| `GET P/repository/commits`, `GET P/activity`, `GET/PUT P/access`, `PUT P/lifecycle` | Read pinned commit history and project activity, manage visibility, and archive or restore a project. |
| `GET P/environments`, `GET E/variables`, `PUT E/variables/{name}`, `POST E/variables/{name}/delete` | List five environment scopes and configure write-only variable values and requirement metadata. |
| `GET E/variables/{name}/versions`, `POST E/variables/{name}/versions/{id}/revoke`, `GET E/secret-audit-log` | Read version metadata, revoke a sealed value and its aliases, and review value-free audit. |
| `POST E/variable-import/validate`, `POST E/variable-import/apply` | Validate or apply pasted content or one uploaded dotenv file. Return names and collision/exposure flags only. |
| `POST P/onboarding/publish`, `GET P/configuration-versions` | Validate requirements and save an immutable configuration with a content digest. Return paginated snapshots without secret values. |
| `GET/POST P/webhooks`, `POST P/webhooks/{id}/register`, `DELETE P/webhooks/{id}` | Stage a receiver, create or reconcile the provider hook, and revoke an existing receiver. |
| `POST /webhooks/{provider}/{id}`, `GET P/webhook-deliveries` | Verify authenticity and expected repository, deduplicate, and record sanitized events. |

Edits carry the last observed draft or environment `revision` in their request body. A concurrent edit returns `409` without writing. Configuration publication checks both revisions in one transaction. Phase 2 uses this per-resource revision contract before the general `ETag` and idempotency conventions for later operations. Provider ingress uses separate signed delivery deduplication.

## Phase 3 execution API

All public routes below use `/api/v1/organizations/{organization_id}`. Project routes include `/projects/{project_id}`. Mutating browser calls require the authenticated session, same-origin validation, and the CSRF header.

| Method and path | Contract |
| --- | --- |
| GET `/executions` | Workspace execution history, bounded by `before` and `limit` |
| GET `/execution-metrics?days=30` | Scoped counts, durations, failure breakdown, recent runs, and project health |
| GET `/execution-fixtures` | Available synthetic demo catalog |
| POST `/execution-fixtures/{key}/import` | Import a bundled Git commit into ordinary project onboarding |
| POST `/projects/{id}/pipeline/preview` | Generate a validated graph from the approved build and additional service configurations. Go patch versions select the approved minor-series image (`1.20`–`1.26`). An unsupported version returns `422 runtime_version_unavailable` with an issue for `build.runtime_version` or `services.<zero-based index>.runtime_version`. |
| GET, POST `/projects/{id}/pipeline/versions` | List immutable versions and publish a validated version |
| POST `/projects/{id}/pipeline/export` | Generate GitHub Actions or GitLab CI YAML and validate optional editor content against the canonical workflow |
| GET, PUT `/projects/{id}/pipeline/policy` | Read the current policy or publish a manager-approved version |
| GET, POST `/projects/{id}/executions` | Browse project history or atomically publish the snapshot and request a run |
| GET `/projects/{id}/executions/{run}` | Pinned metadata, graph, and stage states |
| POST `/projects/{id}/executions/{run}/{action}` | Cancel, retry, rerun, or approve when the role and execution state permit |
| GET `/projects/{id}/executions/{run}/events` | Recorded events after a sequence cursor |
| GET `/projects/{id}/executions/{run}/stream` | Server-sent events with `Last-Event-ID` recovery and periodic authorization checks |
| GET `/projects/{id}/executions/{run}/logs` | Sanitized logs, bounded by cursor, stage, and level |
| GET `/projects/{id}/executions/{run}/logs/download` | Bounded text download |
| GET `/projects/{id}/executions/{run}/results` | Stage attempt metadata, parsed results, and retained artifact metadata |
| GET `/projects/{id}/executions/{run}/artifacts/{artifact}` | Authorized bytes with checksum header |

The separate HTTPS `/worker/v1` endpoint enrolls a permitted worker profile and issues an expiring session. Claim returns an attempt token. Heartbeat, source, value redemption, log append, and finish bind that token to the exact worker and stage. Browser sessions carry no worker authorization.

## Phase 4 security records

Workspace routes use `/api/v1/organizations/{organization_id}/security`. Use `GET /overview` for observed severity and scanner coverage, `GET /findings` for scoped search and filters, and `GET /findings/{id}` for correlated observations. Find or export a report through `GET /reports`, `GET /reports/{id}`, and `GET /reports/{id}/download`. Collection routes support bounded pagination. `GET /projects/{project_id}/executions/{run_id}/security` lists reports for a specific run under the workspace prefix.

`GET /policy` reads workspace minimums. Managers use `PUT /policy` with the current revision. Project policy cannot weaken inherited scanner, severity, or coverage requirements. Eligible project members can assign a finding to themselves for review through `POST /projects/{project_id}/security/findings/{id}/review`. Review does not suppress findings or bypass a gate.

The existing worker finish request may contain one scanner report. The broker checks the approved scanner ID against the fenced attempt and rejects generic scanner artifacts or logs. Report events contain safe identifiers and counts. Finding observations and report downloads include `additional_occurrences` when a report lists multiple sanitized results for the same fingerprint.

## Phase 5 investigation and model contracts

Workspace AI routes begin at `/api/v1/organizations/{organization_id}/ai`. Project AI routes begin at `/api/v1/organizations/{organization_id}/projects/{project_id}/ai`. Writes use the platform session, origin and CSRF controls.

| Route | Contract |
| --- | --- |
| Workspace `GET /overview` | Scoped counts, real usage, validation outcomes, recent investigations and registered agent definitions |
| Workspace `GET /settings`, `PUT /settings`, `POST /settings/probe` | Manager-only profile, optimistic revision, encrypted credential writes, discovery and status |
| Project `GET /investigations`, `POST /investigations` | Scoped list and idempotent start with an optional run, finding or assistant conversation |
| Project `GET /investigations/{id}`, `POST /investigations/{id}/cancel` | Durable task states, result, cancellation by the requester or manager |
| Project `GET /investigations/{id}/events`, `GET /investigations/{id}/stream` | Ordered event read and scoped SSE replay with `Last-Event-ID` |
| Project `GET /investigations/{id}/evidence` | Scoped evidence records and fresh source availability checks |
| Project `POST /investigations/{id}/decision` | Manager review disposition persisted in decision memory |
| Project `GET /conversations` | Requester's saved assistant turns within the project |
| Project `GET /memory`, `GET /memory/search?q=…`, `POST /memory`, `DELETE /memory/{id}`, `PUT /memory/{id}/retention` | Inspect, retrieve and manage project memory with manager-only ingestion, deletion and retention |
| Project `POST /mcp` | Stateless Streamable HTTP for MCP initialization, tools discovery and call, with optional scoped run or finding selection |

MCP clients send `Accept: application/json, text/event-stream`, link a platform session to the endpoint and send the platform CSRF and origin headers. The server supports protocol revisions `2025-11-25` and `2025-06-18`. Tool schemas describe inputs and structured output, and the request is independently authorized against its project, run and finding. [MCP Streamable HTTP specification](https://modelcontextprotocol.io/specification/2025-11-25/basic/transports)

The private model gateway receives version 1 inference contracts. The model produces a compact draft with short evidence aliases. Only the broker expands aliases into the project-scoped evidence UUIDs in the validated report.

## Phase 6 remediation API

Paths are relative to the authenticated workspace prefix. Project paths include `/projects/{project_id}`. Mutations require the normal CSRF header and scoped authorization.

| Method and path | Behavior |
| --- | --- |
| `GET /remediation/overview`, `GET /remediation/proposals`, `GET /remediation/approvals` | Stored dashboard metrics, project-scoped proposal index and filterable approval center. |
| `POST P/remediation/proposals` | Reserve a bounded generation from an existing investigation. Response shows its persisted state. Poll proposal detail for validation and the approval request. |
| `GET P/remediation/proposals/{id}`, `GET P/remediation/proposals/{id}/patch`, `GET P/remediation/proposals/{id}/comparison` | Read the latest immutable patch, download its exact diff and inspect recorded before-and-after evidence. |
| `POST P/remediation/proposals/{id}/cancel` | Cancel an in-progress generation. |
| `GET P/remediation/approvals/{id}`, `POST P/remediation/approvals/{id}/decisions` | Inspect immutable binding, expiry and audit. Approve, reject, request revision or revoke through an authorized reviewer. |
| `PUT P/remediation/approvals/{id}/reviewer` | Assign a pending request to an eligible workspace reviewer and record the assignment. |
| `POST P/remediation/approvals/{id}/apply` | Consume the approval against current authorization and policy. Reconcile the isolated branch and enqueue an idempotent validation run. |
| `GET/PUT P/remediation/policy` | Inspect or publish an optimistic-concurrency approval policy revision. Writing requires an owner or administrator. |
| `GET/POST P/remediation/findings/{id}/reviews` | Read finding disposition and audit history or request approval-backed false-positive review, risk acceptance, temporary suppression or reopening. |

The Security Center findings index also supports the `disposition` filter for current, expired-aware review state. The private writer accepts versioned validation, apply and executor-only archive contracts. The model gateway and read-only MCP transport do not receive the writer identity. [Phase 6 report](docs/phase6-remediation.md)

## Managed GitHub Actions

Project endpoints use `/api/v1/organizations/{organization_id}/projects/{project_id}` and require ordinary session, CSRF and project authorization. A workspace owner or administrator prepares and synchronizes a workflow. The source service has its own authenticated versioned endpoint.

| Endpoint | Contract |
| --- | --- |
| `GET /pipeline/github/workflows` | Return recent immutable workflow revisions, runner selection, unavailable-stage reasons and synchronization state. |
| `POST /pipeline/github/workflows` | Accept `pipeline_version_id` and optional `runner` with `kind` and `group`. Return linted YAML, digest, reviewed base and diff when the prior version is known. A non-platform workflow is reviewed through its GitHub blob URL. |
| `GET /pipeline/github/workflows/{revision_id}` | Return an authorized workflow revision and downloadable YAML text. |
| `POST /pipeline/github/workflows/{revision_id}/synchronize` | Accept `digest` and `replace_existing`. Open or reconcile an isolated PR, or record that identical bytes are installed. `merge_required` includes the PR link. |
| `PUT /pipeline/github/provider` | Set the preferred provider to `github-actions` or `local`. Existing imported repositories start with their prior local default. |
| `GET /pipeline/github/variables/{environment}` | Return synchronization receipts scoped to the repository, connection and environment, including `status_by_variable` (up-to-date, stale, remote_deleted, never_synced). |
| `POST /pipeline/github/variables/{environment}` | Accept `version_id`, `destination` and `replace_existing`. Synchronize the current eligible version as a GitHub secret or variable according to its vault classification. Production requests require an enrolled authorization boundary. |
| `DELETE /pipeline/github/variables/{environment}/{name}` | Delete an environment/repository secret or variable on GitHub and record `remote_deleted_at`. |
| `GET /pipeline/github/environments/{environment}` | Return GitHub environment existence and protection-rule status for the target repository. |
| `POST /executions` | Accept optional `execution_provider` and `github_workflow_id`. A managed request requires an approved revision matching the installed workflow, current policy and exact branch SHA. |
| `GET /executions/{run_id}` | Include GitHub run ID, attempt, revision, URL, synchronized jobs, log availability state and step/evidence state when applicable. |
| `POST /executions/{run_id}/{cancel,retry,rerun}` | Queue a provider operation (`cancel`, `retry` failed jobs, `rerun` workflow) on an identified GitHub run. The broker rechecks scope, attempts and policy before submission. |
| `POST /remediation/proposals/{id}/sync-pr` | Synchronize GitHub PR state, review status and linked validation run outcome for a GitHub-backed remediation proposal. |
| `POST /webhooks/github/app/{connection_id}` | Verify `X-Hub-Signature-256`, deduplicate by `X-GitHub-Delivery`, reject stale/out-of-order events, and auto-enroll push, pull request, workflow run, and job events via `github_enroll_remote_run`. |
| `PUT /organizations/{id}/connections/{connection_id}/webhook-secret` | Store or rotate an encrypted GitHub App webhook secret in Vault. |
| `POST /deployments/github/authorize` | Exchange a GitHub Actions OIDC RS256 JWT (`aud` matching platform origin) verified against 13 bound deployment fields and `jti` anti-replay for a short-lived deployment lease and redacted runtime values. |
| `POST /deployments/github/report` | Verify deployment lease Bearer token and persist health check results and terminal deployment state (`healthy`, `rolled_back`, `failed`). |

Repository enrollment accepts `installation_repository` in place of the optional GitHub `installation_id`. The source broker resolves the installation from the App JWT, verifies access and stores the ID with the sealed credential. Webhook ingress verifies signed bytes and repository identity before persisting a deduplicated event. Lifecycle events wake reconciliation for mapped runs.

## Bring your own AI model

Workspace routes under `/api/v1/organizations/{organization_id}/ai` are restricted to owners and administrators. `/providers` lists configuration metadata and accepts new profiles, including local `connection_mode` (`same_host`, `private_network`, `remote_tunnel`) and manual model identifiers. `PUT /providers/{id}` updates a revision and rotates a write-only credential when supplied. `DELETE /providers/{id}` removes an unreferenced provider. `POST /providers/{id}/discover` fetches available models where supported without mutating active state. `POST /providers/{id}/probe` executes a real structured JSON prompt check via `/v1/probe-model` and records capabilities and explicit verification flags (`adapter_implemented`, `connection_verified`, `model_execution_verified`).

`PUT /routing` accepts `revision`, optional catalog `default` and `fallback` IDs, and agent `overrides`. An override can select a profiled model and set temperature, output tokens, context characters, request time, retries and investigation token limits. Hosted requests require organization opt-in and a project sharing decision at `GET|PUT /projects/{project_id}/ai/sharing`. `PUT /embedding` tests the selected provider and model before allocating its embedding space. `GET /usage` aggregates recorded requests by provider, model, agent and outcome. Cost fields are estimates based on configured rates. The existing `/settings` contract remains available for legacy profiles.
