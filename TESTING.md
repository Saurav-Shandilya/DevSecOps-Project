# Verification strategy

Phase 1 startup and test commands are documented in [README.md](README.md). [PLAN.md](PLAN.md) defines release gates by phase.

| Layer | Coverage |
| --- | --- |
| Backend unit | Detector parsers, dotenv syntax and sanitization, typed contracts, DAG/condition validation, scanner adapters, agent output validation, policy rules, state transitions, digest and approval binding |
| Database and API | Fresh and prior-phase Alembic upgrades, RLS and connection-pool reset, tenant-scoped FKs, registration/session/OIDC, CSRF, RBAC, webhook authenticity and replay, idempotency, optimistic concurrency and effects |
| Execution integration | Real isolated jobs, failed builds/tests, missing scanner coverage, timeout/cancel/retry, durable log replay, worker loss, duplicate messages, fencing, artifact grants and report provenance |
| Secrets and governance | Metadata-only reads, secret versions, masking, atomic import, revocation and lease denial, isolated injection, synthetic trace/log/artifact leak checks, scoped approvals and deployment policy |
| AI and remediation | Real local provider check, unknown evidence and prompt injection rejection, tenant isolation and retention, stale proposals, isolated branch, required validation and verified closure |
| Web tests | Component states and forms, light/dark persistence, field errors, keyboard/palette/navigation, a11y and responsive graph/table alternatives |
| Playwright and real services | Browser import to run, disabled/blocked scenarios, live worker logs, evidence review, two-person approval, post-deployment variables and redeploy, health and rollback |

Use protocol stubs only in isolated tests where failure injection is useful. Mark a real-service gate blocked until it runs against its required provider, local Ollama model, or authorized target. Use ephemeral PostgreSQL, Redis, worker, and object storage for integration and recovery tests. Preserve run IDs, sanitized logs, real report digests and test command output in release evidence.

Use a private demonstration with separate history for a build failure, a test failure, a dependency advisory reported from a dependency-only fixture, a Dockerfile policy issue and a synthetic secret pattern. The dependency-only fixture is never started as an application. No exploit payload or reproduction is needed. Capture the initial failures before approval, record the actual isolated remediation revision and fresh checks, then deploy a corrected application to a protected test environment.

Phase 8 measures availability and latency at a documented reference capacity, exercises backup/restore and worker recovery, and performs browser accessibility checks at mobile, tablet and desktop sizes. Record the exact matrix, environment and gate outcomes in the final report.

## Phase 1 verification

The Phase 1 checks use the TLS Compose application with PostgreSQL and Redis. Browser data was created by Playwright through the actual application and uses synthetic accounts and project names.

| Gate | Status and evidence |
| --- | --- |
| 1A — Compose and migrations | Passed. Compose built and started the development services. The HTTPS readiness endpoint returned `{"status":"available"}`. Alembic reported `20261210_01 (head)` and no schema drift. Reapplying head to the existing volume preserved workspace records. |
| 1B — Identity, authorization, and tenant isolation | Passed for password authentication. The eight backend tests cover Secure/HttpOnly sessions, rotation and logout, CSRF, invalid credentials, rate limiting, invitations, role changes and removal, cross-tenant REST calls, and direct PostgreSQL row security with pooled connection reuse. Playwright exercised the two-user invitation and revocation flow. OIDC remains pending and requires an identity provider and the later integration. |
| 1C — Browser and design system | Passed. Four component tests and two Chromium journeys passed. The journeys cover light by default, account-backed dark persistence, responsive rendering at 1440, 768 and 360 px, workspace switching, keyboard search, mobile navigation focus, project creation, real counts, and planned-module labels. ESLint, TypeScript, Ruff, and the Vite production build passed. |
| Dependency advisories | `npm audit` and `pip-audit` reported no known vulnerabilities in the checked frontend lockfile and resolved Python runtime dependencies after updates. Container image vulnerability scanning belongs to the later security phase. |

The browser pass identified and corrected a password-field accessible name and a delayed role display after a successful team update. The first live desktop render also led to a more compact project/activity layout. Browser automation ran locally. The GitHub Actions workflow is configured for a remote run once the repository is pushed.

To recapture the screenshots from the running Compose stack:

```bash
cd apps/web
DEVSECOPS_SCREENSHOTS=../../docs/screenshots/phase1 npm run test:e2e
```

| Screenshot | Application view |
| --- | --- |
| [Desktop overview](docs/screenshots/phase1/overview-desktop.png) · [Tablet](docs/screenshots/phase1/overview-tablet.png) · [Mobile](docs/screenshots/phase1/overview-mobile.png) | Workspace counts, delivery readiness, projects and activity |
| [Desktop dark](docs/screenshots/phase1/overview-dark.png) · [Mobile dark](docs/screenshots/phase1/overview-mobile-dark.png) | Account theme and responsive layout |
| [Initial overview](docs/screenshots/phase1/overview-empty.png) · [Search palette](docs/screenshots/phase1/command-palette.png) | Empty workspace and live project search |
| [Sign in](docs/screenshots/phase1/sign-in.png) · [Registration](docs/screenshots/phase1/registration.png) · [Workspace creation](docs/screenshots/phase1/create-workspace.png) | Authentication and setup |
| [Onboarding preview](docs/screenshots/phase1/onboarding.png) · [Projects](docs/screenshots/phase1/projects.png) · [Project detail](docs/screenshots/phase1/project-detail.png) · [Planned pipelines](docs/screenshots/phase1/planned-pipelines.png) | Project registration and delivery roadmap |
| [Team](docs/screenshots/phase1/team.png) · [Audit log](docs/screenshots/phase1/audit-log.png) · [Profile](docs/screenshots/phase1/profile.png) · [Workspace settings](docs/screenshots/phase1/workspace-settings.png) | Membership, audit evidence and settings |

## Phase 2 verification

The Phase 2 run used the existing Compose volume. PostgreSQL applied the additive repository and project-lifecycle migrations and preserved all 17 project records present at the time of the final migration. Alembic reported `20261210_03 (head)` and no schema drift.

| Gate | Result |
| --- | --- |
| 2A — Providers and webhooks | Public GitHub and GitLab passed through live HTTPS repository lookup, branch selection and exact SHA, commit listing, and source detection. GitHub App token signing/revocation and both provider webhook registration protocols passed controlled transport tests. Signed push, PR/MR, tampered messages, duplicate receipts, and revocation passed against the real vault and PostgreSQL. Live private repository access and provider-delivered webhooks are blocked pending the test credentials and callback ingress in [REPOSITORIES.md](REPOSITORIES.md). |
| 2B — Project detection and drafts | Passed. The bounded fixture snapshot covers JavaScript and TypeScript, Express, Next.js, React/Vite, FastAPI, Django, Spring Boot with Maven and Gradle, Go modules, and a static site. Browser and API checks confirmed multiple service roots, evidence, editable build settings, draft recovery, and stale-write rejection. Flask detection was also observed during the live GitHub journey. |
| 2C — Environment configuration | Passed. Manual entries, duplicated keys, paste and upload, required and optional declarations, explicit skip, environment isolation, client-exposure acknowledgement, masked inputs, authenticated encryption, audit redaction, version history, and immutable publication were exercised. |
| 2D — Tenant and secret access | Passed. API and direct database tests exercised organization/project isolation, scoped read and write permissions, administrator-only production writes, and revocation. Future workers consume the [lease contract](packages/contracts/secret-lease.schema.json) after Phase 3 implements leases. |

Live repository evidence:

| Provider | Repository | Branch | Pinned commit |
| --- | --- | --- | --- |
| GitHub | `pallets/flask` | `main` | `49943b5a94413a530761350f04e896f76e8d620e` |
| GitLab | `gitlab-org/gitlab-test` | `master` | `ddd0f15ae83993f5cb66a927a28673882e99100b` |

The backend suite passed 22 tests and the frontend suite passed four component tests. Chromium passed four browser journeys, including two Phase 1 regressions and both live public provider workflows. ESLint, TypeScript, Ruff, the Vite production build, Compose configuration and readiness checks, and the resolved Python runtime dependency audit passed. Local tests used controlled provider transport fixtures for credentialed scenarios. The fixtures do not use production tokens or deliver messages to a real webhook.

Run the default fixture and component checks from the repository root as shown in [README.md](README.md). To rerun the public journeys and capture images from the local HTTPS application:

```bash
cd apps/web
DEVSECOPS_LIVE_PROVIDER=1 DEVSECOPS_PHASE2_SCREENSHOTS=../../docs/screenshots/phase2 npm run test:e2e
```

| Screenshot | Application view |
| --- | --- |
| [GitHub selection](docs/screenshots/phase2/repository-selection.png) · [GitLab selection](docs/screenshots/phase2/gitlab-repository-selection.png) · [Workspace repositories](docs/screenshots/phase2/workspace-repositories.png) | Public provider results, branch and head commit preview |
| [Detection](docs/screenshots/phase2/project-detection.png) · [Build configuration](docs/screenshots/phase2/build-configuration.png) · [Repository settings](docs/screenshots/phase2/repository-settings.png) | Service detection, editable suggestions and pinned commit history |
| [Required variable warning](docs/screenshots/phase2/missing-configuration.png) · [Dotenv preview](docs/screenshots/phase2/dotenv-preview.png) · [Variables](docs/screenshots/phase2/environment-variables.png) | Required-variable validation, import preview and status |
| [Secret history](docs/screenshots/phase2/secret-history.png) · [Configuration history](docs/screenshots/phase2/configuration-history.png) | Metadata-only versions and immutable configuration snapshot |
| [Tablet dark](docs/screenshots/phase2/environment-tablet-dark.png) · [Mobile light](docs/screenshots/phase2/environment-mobile.png) · [Mobile dark](docs/screenshots/phase2/environment-mobile-dark.png) | Responsive onboarding at 768 and 360 px |

### Technical debt carried forward

OIDC, cursor pagination for legacy Phase 1 lists, remote GitHub Actions execution, and production TLS remain pending. Phase 2 added cursors for repository and configuration history. The authenticated provider adapters target GitHub.com and GitLab.com. Phase 3 adds build-and-test execution and scoped runtime leases. Deployment remains scheduled for Phase 7.

## Phase 3 acceptance

The verification environment uses the HTTPS Compose stack, PostgreSQL, Redis, and an enrolled worker restricted to the bundled synthetic Git commits. Demo commands run in disposable sandboxes. The demonstrations intentionally use controlled failures and one synthetic runtime variable. Public GitHub and GitLab imports were also exercised in Chromium.

| Gate | Status | Evidence |
| --- | --- | --- |
| 3A — Pipeline generation | Passed | Deterministic generation, mandatory stage and dependency checks, cycle rejection, and native YAML parser tests. `actionlint 1.7.12` validated the GitHub export. GitLab's project CI Lint and runner acceptance are tracked under 3F. |
| 3B — Execution engine | Passed for the synthetic profile | Actual Node, Python, Go and multi-service builds and tests, plus build failure, test failure, parallel stages, timeout, cancellation and recorded retry. PostgreSQL tests exercise duplicate start protection and expired lease rejection. A controlled worker crash removed its sandbox and the scheduler created a second attempt after lease expiry. |
| 3C — Worker security | Blocked for production qualification | Actual fixture settings confirm network isolation, non-root execution, a read-only root, no host binds, and CPU, memory, PID and tmpfs limits. The Python fixture passed using its pinned runtime variable and exported evidence omitted the value. This host requires a registered gVisor `runsc` runtime and an isolated BuildKit adapter for production qualification. |
| 3D — Real-time experience | Passed | Chromium verified genuine logs, stream disconnect/reconnect, artifact download, failed-stage retry, desktop/tablet/mobile layouts, and persistent light and dark themes. RLS tests cover cross-tenant execution and artifact authorization. |
| 3E — Onboarding integration | Passed for local build and test | Browser journeys import a pinned synthetic Git repository, analyze it, save build and environment configuration, validate the graph, review policy and atomically start execution. PostgreSQL tests deny missing required configuration and block required unavailable scans. |
| 3F — Provider execution | Blocked | Generated workflows exist. Managed dispatch and result ingestion remain pending. Verification requires authorized private provider test repositories, appropriate app or project scopes, and enrolled isolated runners. Phase 2 public import evidence is separate. |

### Recorded commands and outputs

- `docker compose --profile test run --build --rm --no-deps api-test` reported 27 passing backend tests. Starlette reported its TestClient deprecation warning.
- `docker compose run --rm --no-deps migrate alembic check` reported no new upgrade operations. The additive migration head is `20261210_04`.
- `npm run lint`, `npm run check`, `npm test`, and the Vite production build succeeded. Four frontend component tests passed. `npm audit --omit=dev` reported zero vulnerabilities after the Monaco version change.
- With `DEVSECOPS_LIVE_WORKER=1` and `DEVSECOPS_LIVE_PROVIDER=1`, Chromium passed all six journeys.
- The [actual fixture evidence](docs/evidence/phase3/fixture-executions.json) contains attempt IDs, exact commits, configuration and pipeline version IDs, status transitions, sanitized logs, test summaries, and artifact checksums. The Node rerun kept the same commit, configuration, and pipeline version. Duplicate rerun requests returned the same new execution ID.
- The [sandbox inspection](docs/evidence/phase3/fixture-sandbox-inspect.jsonl) records the actual Docker runtime, user, network, resource limits, and mount restrictions for a synthetic job.
- The [worker crash record](docs/evidence/phase3/worker-recovery.json) records the watchdog removing the sandbox within 0.46 seconds of the worker crash. The original attempt expired and a second attempt was scheduled. The second attempt was cancelled at the end of the test.
- The [GitHub Actions YAML](docs/evidence/phase3/github-actions.yml) and [GitLab CI YAML](docs/evidence/phase3/gitlab-ci.yml) were generated from the Node demonstration graph.
- Chromium captured the [builder](docs/screenshots/phase3/pipeline-builder-desktop.png), [first-run review](docs/screenshots/phase3/review-and-start.png), [live logs](docs/screenshots/phase3/execution-logs-desktop.png), [failed execution](docs/screenshots/phase3/failed-execution.png), [workspace metrics](docs/screenshots/phase3/workspace-execution-metrics.png), [desktop artifacts](docs/screenshots/phase3/execution-artifacts-desktop.png), [tablet](docs/screenshots/phase3/execution-artifacts-tablet.png), [mobile](docs/screenshots/phase3/execution-artifacts-mobile.png), and [dark theme](docs/screenshots/phase3/execution-dark.png).

Remaining qualification includes arbitrary repository execution on the dedicated gVisor host, Java Maven and Gradle execution with approved dependency caches, isolated BuildKit and sensitive build mounts, remote provider orchestration, and private S3-compatible storage. Existing OIDC, broader pagination, remote GitHub Actions verification, production TLS, authorized private import, and remote webhook delivery remain tracked.
