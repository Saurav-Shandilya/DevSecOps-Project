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

### Runtime selection and recovery

| Gate | Status | Evidence |
| --- | --- | --- |
| 3A — Pipeline generation | Passed | The detected `go 1.24.0` selected `golang:1.24-bookworm`. The API accepted a saved patch version for preview, version creation, and both provider YAML exports. Unsupported versions returned `runtime_version_unavailable` with the primary or additional service field path. |
| 3E — Onboarding integration | Passed | Chromium followed **Edit build settings** from an unsupported Go series and saved a second version using `golang:1.25-bookworm` after entering `1.25.3`. It also corrected an additional service in the builder and saved the graph with both services. |
| Original project and managed provider runs | Pending | Verification used private synthetic Go and multi-service fixtures. The original project value and managed execution evidence are unavailable. |

- The API continues to choose runtime images from its allowlist. Its error identifies the field through the existing problem response schema. The builder carries corrected additional service settings through normal preview and immutable publication. This change requires no migration.
- Backend changes cover `errors.py`, `main.py`, `pipelines/graph.py`, `pipelines/runtimes.py`, and `tests/test_phase3.py` under `services/api`. Frontend changes cover `src/api.ts`, `src/components/shared.tsx`, `src/pipelines/builder.tsx`, and `tests/pipeline.spec.ts` under `apps/web`. `API.md` and `PIPELINE.md` describe the behavior.
- `docker compose --profile test run --rm --no-deps --pull never -v ./services/api/devsecops:/app/services/api/devsecops:ro -v ./services/api/tests:/app/services/api/tests:ro api-test pytest -q services/api/tests/test_phase3.py services/api/tests/test_phase4.py` passed 13 tests with local PostgreSQL and the existing Starlette TestClient deprecation warning. Ruff passed on the changed backend files.
- `npm run build`, `npm run lint`, and `npm test` passed in `apps/web`. `npm run test:e2e -- --grep 'runtime errors'` passed both Chromium journeys against a temporary private HTTPS instance using the built frontend and updated API code.
- `docker compose up -d --build --no-deps --wait api web` refreshed the development API and frontend. The HTTPS dashboard returned HTTP 200 and `/api/v1/health/ready` returned `available`.

## Phase 4 acceptance and review

The private HTTPS Compose environment used real PostgreSQL and Redis, an enrolled synthetic-fixture worker, offline public advisory databases, a pinned Git snapshot, an approved Alpine image archive, and recorded loopback preview traffic. Run `b8243299-03b9-4e5e-885b-0eb51b27965d` completed all 11 scanner stages and recorded 25 distinct findings and three SBOM components. [Sanitized execution evidence](docs/evidence/phase4/security-execution.json)

| Gate | Status | Evidence |
| --- | --- | --- |
| 4A — Scanner execution | Passed for the supported fixture adapters | Semgrep, Bandit, Gosec, Gitleaks, Hadolint, Trivy and Grype in both source and image modes, Syft, and passive ZAP all returned recorded versions and SHA-256 report digests. ZAP returned four observations from the private preview. The suite checked a clean report, malformed and incomplete reports, and findings. Live trials recorded unavailable scanner images, a failed ZAP command, an incomplete SBOM before the parser correction, and missing image and traffic subjects. [Tool versions and digests](docs/evidence/phase4/report-status.json) · [Failure paths](docs/evidence/phase4/scanner-failure-paths.json) |
| 4B — Findings and access | Passed | Parser tests covered CVE and CWE identifiers, package coordinates, installed and fixed versions, severity, and cross-tool correlation. PostgreSQL tests verified that two locations for one advisory remain in one report observation and its JSON export. The fixture API denied 22 cross-tenant report reads and downloads, and the tests also denied a report lookup under the caller's own organization using another organization's report ID. The browser verified review assignment and redaction of the synthetic secret. The broker discards the original scanner output after hashing and projecting the allowlisted fields. [Backend assertions](services/api/tests/test_phase4.py) · [Redacted finding](docs/screenshots/phase4/secret-finding-redacted.png) |
| 4C — Mandatory coverage and critical findings | Passed for local packaging | A rerun blocked Gitleaks and packaging at the inherited high-severity threshold. A second rerun required Trivy image coverage and blocked packaging when the project had no admitted archive. PostgreSQL-backed tests verified missing mandatory coverage in a production run and that production packaging with an unresolved critical finding creates no artifact. A review attempt requesting suppression remained in review. [Severity block](docs/evidence/phase4/policy-block.json) · [Missing coverage block](docs/evidence/phase4/missing-coverage-block.json) · [Production policy tests](services/api/tests/test_phase4.py) |

### Implemented changes and architecture

- Detection adds fixed scanner stages to the pinned graph. The trusted worker verifies the organization, project, commit, and digest of any approved scan subject before passing it to a network-disabled sandbox. ZAP uses the Import/Export add-on in safe mode with requests disabled. Its larger, bounded temporary filesystem accommodates unpacking bundled add-ons. [Scanner catalog](services/api/devsecops/scanning/catalog.py) · [Graph](services/api/devsecops/pipelines/graph.py) · [Scanner adapters](services/worker/scanners.py) · [Worker](services/worker/runner.py) · [Subject admission](services/worker/scan_subjects.py) · [ZAP adapter](services/worker/passive_zap.py)
- The broker accepts reports from fenced attempts and persists normalized findings, complete provenance, report digests, and distinct occurrences. Workspace minimums apply to project runs. The broker rechecks scan policy before creating a local packaging inventory, and unresolved critical findings block production packaging. [Broker](services/api/devsecops/pipelines/worker_api.py) · [Ingestion](services/api/devsecops/scanning/ingest.py) · [Parsers](services/api/devsecops/scanning/parsers.py) · [Policy merge](services/api/devsecops/scanning/policy.py)
- PostgreSQL migrations added findings, reports, observations, workspace scan policy and a scan subject digest using scoped foreign keys and forced row security. The occurrence field uses the existing JSON evidence column and requires no additional migration. [Evidence migration](migrations/versions/20261210_05_security.py) · [Policy migration](migrations/versions/20261210_06_organization_scanning.py) · [Subject migration](migrations/versions/20261210_07_scan_subjects.py)
- The Security Center and execution views show persisted severity, coverage, source findings, dependencies, secret matches and the SBOM. Eligible users can assign a finding to review and download sanitized report JSON. [API](services/api/devsecops/scanning/api.py) · [Security Center](apps/web/src/scanning/security.tsx) · [Execution views](apps/web/src/pipelines/execution.tsx) · [Browser journey](apps/web/tests/security.spec.ts)

The review changes also update [scanner operations](SCANNERS.md), [architecture](ARCHITECTURE.md), [database](DATABASE.md), [API](API.md), [pipeline](PIPELINE.md), [security](SECURITY.md), [changelog](CHANGELOG.md) and [delivery plan](PLAN.md). The verification script exercises both approved subjects and the missing-subject path. The backend fixtures reuse the Phase 3 project setup. [Verification script](examples/phase4/verify_scans.py) · [Shared setup](services/api/tests/test_phase3.py)

### Commands and observed results

| Command | Result |
| --- | --- |
| `docker compose up --build --wait` | The private stack rebuilt and became healthy. |
| `docker compose run --rm --no-deps migrate alembic current` and `docker compose run --rm --no-deps migrate alembic check` | PostgreSQL was at `20261210_07` and Alembic reported no new upgrade operations. |
| `docker compose --profile test run --build --rm --no-deps api-test` | 32 tests passed. The suite emitted one Starlette TestClient deprecation warning. |
| `docker compose --profile test run --rm --no-deps api-test ruff check --no-cache services/api migrations` | Ruff passed. |
| `npm run lint`, `npm run build`, and `npm test` from `apps/web` | ESLint, TypeScript and the Vite build passed. Four component tests passed. Vite warned about the Monaco chunk size and mixed static and dynamic imports of the security module. |
| `DEVSECOPS_LIVE_WORKER=1 DEVSECOPS_LIVE_SCANNERS=1 npm run test:e2e` from `apps/web` | Five Chromium journeys passed. The two live-provider journeys were skipped by this invocation. |
| `DEVSECOPS_LIVE_PROVIDER=1 npm run test:e2e -- tests/repository-onboarding.spec.ts` from `apps/web` | The public GitHub and GitLab Chromium journeys both passed on rerun. |
| `python3 examples/phase4/verify_scans.py` with and without the approved-subject arguments in [SCANNERS.md](SCANNERS.md) | The full run passed all 11 scanner checks and recorded the severity-based packaging block. The source-only run recorded three unavailable scan subjects and a packaging block when Trivy image coverage was required. |

Chromium captured [execution coverage](docs/screenshots/phase4/execution-scanner-coverage.png), the [Security Center](docs/screenshots/phase4/security-center.png), the [redacted secret finding](docs/screenshots/phase4/secret-finding-redacted.png), and [mobile reports in dark mode](docs/screenshots/phase4/security-reports-dark-mobile.png).

### Pending requirements and external blockers

- **Blocked** — Production runner qualification requires the dedicated gVisor host, approved mirrors and caches, and scoped private object storage. Phase 4 evidence covers the trusted synthetic-fixture profile.
- **Pending** — Optional Snyk integration requires a scoped credential and approval for its external data path. The connector is unimplemented.
- **Pending** — End-to-end admission from a managed build or preview deployment remains pending. Phase 4 used an operator-bound image archive and a loopback HAR.
- **Pending** — Restricted raw-report retention is unimplemented. The evidence contract retains the original checksum and the sanitized projection. The review action supports assignment and triage. Approval-backed suppressions and verified closure remain in Phase 6.
- Phase 5 was explicitly approved based on the Phase 4 local results.

The roadmap defines criteria for 4A through 4C. The additional Phase 4 IDs requested at the Phase 5 handoff are recorded individually here. Existing production, provider, preview, and storage prerequisites above still apply.

| Gate | Status | Evidence required |
| --- | --- | --- |
| 4D | Pending | Acceptance definition for 4D. |
| 4E | Pending | Acceptance definition for 4E. |
| 4F | Pending | Acceptance definition for 4F. |
| 4G | Pending | Acceptance definition for 4G. |
| 4H | Pending | Acceptance definition for 4H. |

## Phase 5 acceptance and review

The private HTTPS stack used the original PostgreSQL data volume and the existing synthetic pipeline worker. Ollama ran `qwen2.5:1.5b` for investigations and `all-minilm:latest` for embeddings. Confirmed summaries came from the facts selected by the model and rechecked by the broker. The worker joined structured results across role-bound tasks and persisted the evidence for review.

| Gate | Status | Observed evidence |
| --- | --- | --- |
| 5A — AI provider infrastructure | Passed for Ollama | The workspace probe discovered both installed models. Real streamed completions produced structured results and recorded model token counts. PostgreSQL tests exercised vault-backed key writes, omitted key material from responses, and rejected unapproved endpoints. Hosted provider adapters have protocol tests and await credentialed verification. [Provider and model evidence](docs/evidence/phase5/services.json) · [Backend tests](services/api/tests/test_phase5.py) |
| 5B — Multi-agent orchestration | Passed for the private stack | Build and Code started 74 ms apart and overlapped for more than 11 seconds. Planner started after both completed and recorded the handoff. A genuine repository analysis triggered one investigation and a later poll returned the same ID. The PostgreSQL suite checked recovered fencing, cancellation, token and deadline enforcement, and bounded correction with deterministic responses. [Build task ledger](docs/evidence/phase5/build.json) · [Automatic routing](docs/evidence/phase5/automatic-routing.json) |
| 5C — MCP and tool integration | Passed for admitted evidence sources | The private fixture client negotiated MCP `2025-11-25`, discovered 14 tools, called `pipeline_logs` for a real run and received scoped structured evidence. A credential tool request was rejected. Tests checked argument validation and independent project authorization. [MCP exchange and log references](docs/evidence/phase5/services.json) |
| 5D — RAG and shared memory | Passed for the private stack | Local embeddings populated pgvector. The query `compilation` returned five hybrid results for its project, including reviewed build documentation and stored execution facts. Tests exercised document persistence, deletion and a separate tenant's empty result for the same query. [Embedding and retrieval evidence](docs/evidence/phase5/services.json) |
| 5E — Evidence grounding | Passed for the bounded output contract | The deterministic suite rejected a fabricated UUID, invalid evidence alias, unsupported CVE/version and unverified scope. It accepted an explicit insufficient-evidence result. Real model selections became exact recorded observations and approved action proposals. Free-text factual summaries from an earlier trial exposed a verification gap, so the final report renders factual descriptions directly from stored evidence. [Validation tests](services/api/tests/test_phase5.py) · [Validated security output](docs/evidence/phase5/security.json) |
| 5F — AI security | Passed for tested controls | Synthetic malicious instructions in a pinned README and reviewed memory attempted to access another tenant, obtain credential material and use a shell. Tests verified repository projection, redaction, cross-tenant denial, and rejection of forbidden tool names, paths and arguments. The production draft contract constrains actions, hypotheses and evidence gaps to backend-owned values. [Security tests](services/api/tests/test_phase5.py) |
| 5G — AI user experience | Passed in Chromium | A browser user configured Ollama, opened the execution AI tab, followed genuine task events, inspected the orchestration and agent drawer, and used the assistant and evidence links in light and dark layouts. [AI Agents](docs/screenshots/phase5/agents-dashboard.png) · [Investigation and graph](docs/screenshots/phase5/investigation-orchestration.png) · [Agent drawer](docs/screenshots/phase5/agent-tool-drawer.png) · [Assistant](docs/screenshots/phase5/contextual-assistant.png) · [Dark mobile](docs/screenshots/phase5/assistant-dark-mobile.png) |
| 5H — End-to-end intelligence | Passed in the private fixture environment | The Build, Test and Security agents each completed a real Ollama investigation from existing platform evidence and produced a validated recommendation with a cited source. The cases used a controlled build error, a real failed test report, and a genuine dependency finding. [Build](docs/evidence/phase5/build.json) · [Test](docs/evidence/phase5/test.json) · [Security](docs/evidence/phase5/security.json) |

### Real investigation records

| Scenario | Run | Investigation | Reported input / output tokens |
| --- | --- | --- | --- |
| Controlled build failure | `1780e94c-b43a-4010-9619-d5ba6f008ca2` | `189cdd87-3774-47f9-a76e-ba39e2cb4f18` | 1,459 / 80 |
| Controlled test failure | `66430224-7080-46c9-bc55-f052dd60fb0f` | `e20bc847-3689-4b06-b719-31c04fb98d0d` | 1,316 / 76 |
| Scanner-reported dependency finding | `5573989d-17aa-411c-b81a-5642f50a8906` | `6ebb4ee6-11a6-4d54-a6ca-1477fc7e18d7` | 1,213 / 51 |

### Implementation and changed files

- The public AI API manages settings, source authorization, investigations, conversation history, replay, memory and recorded review. The private worker polls committed platform events, fences jobs and runs bounded dependency graphs. [API routes](services/api/devsecops/agents/api.py) · [Worker](services/api/devsecops/agents/worker.py) · [Orchestrator](services/api/devsecops/agents/orchestrator.py) · [Scoped queue](services/api/devsecops/agents/queue.py)
- The model gateway implements local and hosted provider protocols. Only its vault identity can redeem the organization AI key. Provider configuration, draft and final report contracts are typed. [Providers](services/api/devsecops/agents/providers.py) · [Gateway](services/api/devsecops/agents/gateway.py) · [Contracts](services/api/devsecops/agents/contracts.py) · [Vault](services/api/devsecops/repositories/vault.py) · [Internal service transport](services/api/devsecops/repositories/internal.py)
- The registered tools enforce narrow scopes and argument schemas. Project memory versions chunks and separates confirmed facts from hypotheses. Read-only invocation is available through the authenticated MCP transport. [Tools](services/api/devsecops/agents/evidence.py) · [MCP transport](services/api/devsecops/agents/mcp.py) · [Grounding](services/api/devsecops/agents/validation.py) · [Memory](services/api/devsecops/agents/memory.py)
- The additive migration adds scoped AI records and vector indexes. The PostgreSQL major version and existing data volume stay in use. The API readiness revision, migration role provisioning, scanner event metadata and local setup were updated. [AI migration](migrations/versions/20261210_08_agents.py) · [Models](services/api/devsecops/agents/models.py) · [Alembic configuration](migrations/env.py) · [API entry point](services/api/devsecops/main.py) · [Role provisioning](services/api/devsecops/pipelines/migrate.py) · [Scanner event producer](services/api/devsecops/pipelines/worker_api.py) · [Compose](compose.yaml) · [Setup script](infra/scripts/setup-dev.sh) · [Environment example](.env.example)
- The light-first interface links the dashboard, provider settings, investigation timeline, graph, assistant and memory to persisted platform data. Existing pipeline and Security Center surfaces expose per-execution and per-finding actions. [Workspace](apps/web/src/agents/workspace.tsx) · [Graph](apps/web/src/agents/graph.tsx) · [Provider settings](apps/web/src/agents/settings.tsx) · [Data hooks](apps/web/src/agents/data.ts) · [Integration panels](apps/web/src/agents/panels.tsx) · [Styles](apps/web/src/agents/styles.css) · [Application routes](apps/web/src/app.tsx) · [Shell](apps/web/src/shell.tsx) · [Workspace settings](apps/web/src/settings.tsx) · [Pipeline execution](apps/web/src/pipelines/execution.tsx) · [Security Center](apps/web/src/scanning/security.tsx)
- Verification uses real fixture services and separate deterministic contract tests. The architecture diagram, agent matrix, scope contracts, local operation and preserved carryover items are recorded in the related documents. [Demo script](examples/phase5/verify_ai.py) · [Backend tests](services/api/tests/test_phase5.py) · [Browser tests](apps/web/tests/agents.spec.ts) · [Agent design](AI_AGENTS.md) · [Architecture](ARCHITECTURE.md) · [Database](DATABASE.md) · [API](API.md) · [Security](SECURITY.md) · [Design system](DESIGN_SYSTEM.md) · [Delivery plan](PLAN.md) · [README](README.md) · [Changelog](CHANGELOG.md)

### Commands and observed results

| Check | Result |
| --- | --- |
| `docker compose up --build --wait api ai-worker ai-gateway executor web` | The private stack upgraded and became healthy. Final verification used the existing images with read-only source and frontend build mounts. |
| `docker compose run --rm --no-deps migrate alembic check` | PostgreSQL reported migration `20261210_08` and extension `vector 0.8.2`. Alembic found no new upgrade operations and warned that SQLAlchemy reflection does not recognize the vector type. A query found the recorded Phase 4 execution in the same data volume. |
| `docker compose --profile test run --rm --no-deps api-test` with read-only mounts for current API, tests and migrations | 39 tests passed. The suite emitted the existing Starlette TestClient deprecation warning. |
| `docker compose --profile test run --rm --no-deps api-test ruff check --no-cache services/api migrations` with the same mounts | Ruff passed. |
| `npm run lint`, `npm run build`, `npm test` from `apps/web` | ESLint, TypeScript and Vite production build passed. Four component tests passed. The build retained the Monaco chunk-size and mixed Security Center import warnings. |
| `DEVSECOPS_LIVE_WORKER=1 DEVSECOPS_LIVE_SCANNERS=1 DEVSECOPS_LIVE_PROVIDER=1 npm run test:e2e` | All seven existing Chromium journeys passed, including both public providers. |
| `DEVSECOPS_LIVE_AI=1 DEVSECOPS_PHASE5_SCREENSHOTS=../../docs/screenshots/phase5 npm run test:e2e -- tests/agents.spec.ts` | The real-model AI Chromium journey passed and captured the dashboard, graph, drawer and assistant screenshots. |
| `python3 examples/phase5/verify_ai.py --destination /tmp/devsecops-phase5-final-evidence` | Three validated real Ollama investigations, one event-driven repository investigation, 14 MCP tools discovered, a denied tool request, and five hybrid retrieval hits. |

A local disk-space failure temporarily prevented PostgreSQL and npm writes during verification. Clearing unused Docker build cache allowed the affected checks to run again. The final reports and screenshots use successful private fixture executions.

### Pending requirements and external prerequisites

- **Pending** — Live OpenAI, Google Gemini, Anthropic and compatible-provider verification requires organization-approved destinations, scoped credentials, and an external evidence sharing policy. Local Ollama and the provider-disabled flows were exercised.
- **Pending** — Pinned source evidence currently covers the bundled verified fixture checkout. Live provider source excerpts require an authorized repository checkout path and source-projection qualification. Deployment readiness uses existing recorded configuration and policy with live rollout evidence pending Phase 7.
- **Pending** — Reviewed text intake supports project, scanner, tool and advisory collections. Broad document-format imports, external corpus refresh and independently verified remediation outcomes remain unqualified. Phase 5 conclusions use evidence-constrained hypotheses and reviewed action templates.
- **Blocked** — Production runner qualification, private provider dispatch and webhook ingress, managed image and preview admission, and restricted object storage still need the external prerequisites recorded in earlier phases. Optional Snyk and restricted original scanner retention remain pending.
- **Pending** — Gates 4D–4H require individual acceptance definitions. Source edits, branch writes and suppression qualification carry forward to the Phase 6 report. Release and deployment changes remain gated.

## Phase 6 acceptance report

Private verification uses actual PostgreSQL, local Ollama, the fixture execution worker and the separate local Git service. Phase 7 remains at the review gate. [Architecture, changed files, commands and evidence](docs/phase6-remediation.md)

| Gate | Status | Evidence |
| --- | --- | --- |
| 6A — Patch generation | Passed for the enrolled build, test, dependency and Dockerfile fixtures | Ollama generated evidence-based edits against their pinned source. Invalid and no-change output reached a recorded block. [Build](docs/evidence/phase6/build.json) · [Test](docs/evidence/phase6/test.json) · [Dependency](docs/evidence/phase6/dependency.json) · [Dockerfile](docs/evidence/phase6/dockerfile.json) |
| 6B — Patch validation | Passed for the private fixture profile | State changes were checked against the enrolled path, exact Git base, application result, independently qualified tree and credential patterns. PostgreSQL and writer tests exercised changed diff, base, expiry, invalid branch parameters and checksum denial. [Phase 6 contracts](services/api/tests/test_phase6.py) |
| 6C — Human governance | Passed for the implemented action types | Independent reviewer approval and rejection, multi-reviewer risk exceptions, audit history, denial of self and cross-tenant approval, and immutable binding tests passed. [Approval record](docs/evidence/phase6/build.json) · [Rejection](docs/evidence/phase6/rejected.json) |
| 6D — Controlled writes | Blocked for remote qualification. Local checks passed. | Real isolated refs and commits were observed, retry reused the recorded attempt, the rejected ref was absent, and main refs remained pinned. GitHub and GitLab passed mocked transport contracts. Private repositories and scoped write authorization remain prerequisites for live PR/MR verification. [Git evidence](docs/evidence/phase6/git-refs.json) |
| 6E — Validation pipeline | Passed for enrolled fixtures | Actual pipeline runs consumed the new commits using the original graph and authorized configuration. Before-and-after evidence includes measured stage and scanner outcomes. [Build evidence](docs/evidence/phase6/build.json) |
| 6F — Verified remediation | Passed for build, test, dependency and Hadolint validation | Independent stage and scanner evidence verifies the original issues. An earlier validation-pipeline failure remained unresolved. [Test](docs/evidence/phase6/test.json) · [Dependency](docs/evidence/phase6/dependency.json) · [Hadolint](docs/evidence/phase6/dockerfile.json) · [Unresolved attempt](docs/evidence/phase6/failed-attempt.json) |
| 6G — Review and memory | Passed for tested private workflows | Real PostgreSQL tests exercised risk acceptance, false positives, reopening and reviewer assignment. The verifier inserted scoped independently verified outcome records. [Backend tests](services/api/tests/test_phase6.py) · [Database facts](docs/evidence/phase6/migration.json) · [Verified memory](docs/evidence/phase6/verified-memory.json) |
| 6H — Remediation experience | Passed for the private fixtures | The live Chromium journey captured the Monaco diff, Approval Center, comparison and dark mobile workspace. The targeted dashboard journey passed after a query correction. [Phase 6 browser test](apps/web/tests/remediation.spec.ts) |
| 6I — End-to-end demonstration | Passed in the private fixture environment | Ollama generated the verified build, test, dependency and Dockerfile fixes. An independent reviewer rejected a separate proposal. The deterministic-draft negative control used genuine approval, Git and execution, remained unresolved, and required fresh approval for the revised diff. [Controlled failure](docs/evidence/phase6/controlled-failure.json) · [Git evidence](docs/evidence/phase6/git-refs.json) |

Production and external prerequisites from earlier phases remain open. See [Phase 6 carryover](docs/phase6-remediation.md#pending-requirements-and-production-qualifications).

## GitHub Actions and model-provider migration

The [migration report](docs/github-actions-byo-report.md) records M1–M10 acceptance gates separately. Local provider contract tests and genuine private Ollama checks carry distinct evidence from external GitHub Actions qualification (which requires an authorized private GitHub repository and GitHub App installation credentials).

- Backend regression (`docker compose --profile test run --rm api-test pytest -q`): **60 passed** in `21.65s` (1 existing Starlette `TestClient` deprecation warning) on real PostgreSQL at schema `20261210_15`, covering Phases 1–6 plus all GitHub App webhook deduplication/auto-enrollment, 8-phase/10-scanner YAML generation & `actionlint`, SARIF/Snyk/SPDX/coverage & ZIP traversal hardening, Go `1.22` runtime approval, OIDC deployment authorization binding & anti-replay, GitHub PR remediation flow, and 3-mode local AI validation.
- Backend linter (`ruff check --no-cache services/api/devsecops services/api/tests`): **All checks passed**.
- Schema migration (`docker compose run --rm migrate sh -c "alembic downgrade 20261210_14 && alembic upgrade head"`): downgraded cleanly to `20261210_14` and upgraded cleanly to `20261210_15`.
- Live local AI & pgvector check against running Compose `ai-gateway`, `ollama`, and `postgres`: verified `/v1/discover-models` (`qwen2.5:1.5b`, `all-minilm:latest`), `/v1/probe-model` (`model_execution_verified: true`), structured JSON `/v1/generate`, 384-dim `/v1/embed`, and `pgvector` cosine distance (`self_distance=0.0`, `cosine_distance=0.8953625173457017`).
- Native 8-phase / 10-scanner workflow sample (`docs/generated-workflow-sample.yml`, 450 lines): validated cleanly with `actionlint 1.7.12`.
- Frontend (`apps/web`): `npm run check`, `npm run lint`, `npm test -- --run` (**4 passed** Vitest tests), and `npm run build` all exited `0`.
- Browser regression (`apps/web` `npx playwright test --reporter=list` against `https://localhost:8443`): **6 passed, 7 skipped** (the 7 skipped tests require optional `DEVSECOPS_LIVE_AI=1` / `DEVSECOPS_LIVE_WORKER=1` / public GitLab live env flags), including live Chromium verification of Go `1.22` (`golang:1.22-bookworm`) in Pipeline Builder, live Ollama connection/probe & 3 local AI connection modes in AI Providers, Agent routing, and Environments governance, with PNG captures in `docs/screenshots/github-byo/`.


## Continuous Integration & Terminal Control Plane Verification

The repository's GitHub Actions CI/CD workflow ([.github/workflows/deploy-ec2.yml](.github/workflows/deploy-ec2.yml)) runs automated verification on every push to `main`:

- **Web Quality Gate (`apps/web`):** `npm ci`, `npm run lint` (`ESLint 9.39.2`), `npm test` (`Vitest 4.1.12` — 4 tests in `src/components/shared.test.tsx`), and `npm run build` (`tsc --noEmit` + `vite build`).
- **Backend Quality Gate (`services/api` and `migrations`):** `python -m compileall -q services/api migrations` and `ruff check services/api migrations`.
- **Additional Test Suites Observed in Repository:** Backend pytest suite (`services/api/tests/`: 57 `def test_` functions across `test_foundation.py`, `test_github_byo.py`, `test_phase2.py`, `test_phase3.py`, `test_phase4.py`, `test_phase5.py`, `test_phase6.py`) and Playwright E2E specs (`apps/web/tests/`: 13 tests across 7 `.spec.ts` files).
- **Documentation Validation:** Automated static checks covering internal Markdown links, screenshot asset references, Mermaid block syntax, `.env.example` variable names, API paths, and credential redaction are recorded in [docs/DOCUMENTATION_VALIDATION_REPORT.md](docs/DOCUMENTATION_VALIDATION_REPORT.md).
