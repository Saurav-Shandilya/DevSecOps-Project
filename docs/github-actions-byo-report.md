# GitHub Actions and BYO model migration report

The managed GitHub Actions and AI Providers paths are implemented in part. GitHub Actions becomes the preference for newly connected GitHub projects. The existing local executor, fixture workflows, agent DAG, and remediation workflow remain available. Live GitHub Actions, private repository mutation, deployment authorization, and GitHub remediation have open acceptance requirements.

## Deliverables and decisions

- The architecture diagram and trust model are in [Architecture](../ARCHITECTURE.md#github-actions-and-model-provider-architecture). The implementation sequence is in the [migration plan](github-actions-byo-migration.md).
- Generated [native workflow example](evidence/github-byo/devsecops.yml) contains pinned Actions references and executable initialization, build, test, scanner and artifact inventory jobs. It passed `actionlint 1.7.12`. The example has no external GitHub run associated with it.
- The browser captured [AI Providers](screenshots/github-byo/ai-providers.png), [Build Agent model override](screenshots/github-byo/agent-model-overrides.png), and [local pipeline monitoring](screenshots/github-byo/local-pipeline-monitoring.png). The pipeline screenshot displays a real queued fixture run in the private database. The provider screen shows a real `qwen2.5:1.5b` Ollama probe and the Build Agent override saved through the API.
- [Browser verification data](evidence/github-byo/browser.json) records the fixture run and configured embedding dimensions. The [model smoke evidence](evidence/github-byo/model-smoke.jsonl) records genuine Ollama discovery, structured inference and embeddings. The custom-compatible endpoint used a synthetic HTTP responder and verified model discovery and inference transport.
- GitHub binding uses repository ID, workflow blob, provider run ID, attempt and commit. Post-merge branch changes require refreshing the pinned platform configuration. The reviewed repository's pre-existing files remain under the GitHub PR review boundary. Installation tokens stay in the private source service.
- GitHub cancellation and rerun use durable submission claims. An ambiguous request is reconciled with GitHub before retrying. GitHub evidence is size limited, scope checked and verified against available hashes. Missing coverage is visible. Deployment and secret consumption by generated jobs require an additional authorization boundary.
- The model catalog preserves a prior workspace profile when a catalog default is selected. Hosted requests require a scoped data-sharing decision. Usage records outcomes, latency and reported tokens. Embedding model changes use separate vector spaces and retain source documents and keyword retrieval.

## Changed files

| Area | Paths |
| --- | --- |
| GitHub or execution backend | `services/api/devsecops/pipelines/{api,service,worker_api,github_api,github_models,github_reconcile,github_workflow}.py`, `services/api/devsecops/repositories/{connections,contracts,github_actions,models,onboarding,providers,source,vault,webhooks}.py`, `services/api/devsecops/scanning/parsers.py` |
| Model and evidence backend | `services/api/devsecops/agents/{api,catalog,contracts,embeddings,evidence,gateway,models,orchestrator,providers,worker}.py`, `services/api/devsecops/remediation/proposals.py` |
| Routing, migration and runtime | `services/api/devsecops/main.py`, `services/api/Dockerfile`, `services/api/requirements.txt`, `compose.yaml`, `.env.example`, `migrations/env.py`, `migrations/versions/20261210_{12_github_execution,13_model_catalog,14_github_variable_sync}.py` |
| Frontend | `apps/web/src/agents/{catalog,settings}.tsx`, `apps/web/src/agents/data.ts`, `apps/web/src/pipelines/{builder,execution,github}.tsx`, `apps/web/src/pipelines/types.ts`, `apps/web/src/repositories/{environment,project,provider-picker}.tsx`, `apps/web/src/repositories/types.ts` |
| Tests and evidence | `services/api/tests/test_github_byo.py`, `services/api/tests/test_phase2.py`, `docs/evidence/github-byo/`, `docs/screenshots/github-byo/` |
| Contracts, operations and roadmap | `ARCHITECTURE.md`, `API.md`, `DATABASE.md`, `PIPELINE.md`, `SECURITY.md`, `AI_AGENTS.md`, `REPOSITORIES.md`, `DEPLOYMENT.md`, `SCANNERS.md`, `PLAN.md`, `TESTING.md`, `README.md`, `CHANGELOG.md`, `docs/github-actions-byo-migration.md` and this report |

## Verification status

| Acceptance check | Status | Observed evidence or remaining requirement |
| --- | --- | --- |
| Real GitHub App installation and authorized private repository access | Blocked | The private development database contained GitHub fixture repositories. Live qualification needs an identified private demo repository with authorized GitHub App access and an approved branch. API contracts check App JWT construction and installation token lifecycle. |
| Native YAML generation | Passed | Hosted workflow passed actionlint. A self-hosted workflow serializes a dedicated Linux runner group and omits the pull request trigger. |
| Workflow synchronization and approval-backed PR | Blocked | PostgreSQL contract tests cover review, replacement acknowledgment, tenant scope and idempotent replay. The live GitHub write needs the approved private repository and branch. |
| GitHub Actions dispatch and job/step synchronization | Blocked | Provider integration code and PostgreSQL contract exercise the durable run binding. Live run and job IDs are pending. Push and PR jobs can execute from generated triggers after installation. Independent automatic push and PR enrollment into platform history is pending. |
| Lifecycle signature and duplicate validation | Passed | Local regression exercises the raw signature, invalid signature rejection, repository scope and replay deduplication. Live webhook delivery needs an authorized public TLS receiver. |
| Actual log, artifact and test report retrieval | Blocked | Local contracts exercise bounded ZIP and JUnit parsing. GitHub redirects, eventual availability and exact attempt handling need qualification with a real run. |
| Security report ingestion | Passed for local execution | The existing Security Center regression parses bounded machine reports, preserves scoped observations and blocks missing coverage. [Local scan evidence](evidence/phase4/security-execution.json). A real GitHub scanner artifact and report ID remain pending. |
| Environment secret synchronization | Blocked for GitHub | Real PostgreSQL tests verify current-version scope, encrypted vault storage, receipt idempotency and destination isolation. A local libsodium test decrypts the sealed box with the destination key. A real GitHub environment with appropriate App permissions is needed. |
| GitHub-hosted and self-hosted runner execution | Blocked | Hosted execution requires the approved private repository. Self-hosted qualification additionally requires an enrolled dedicated Linux runner group. |
| Genuine AI investigation from GitHub Actions evidence | Blocked | Build, test and scanner evidence use existing scoped investigation tools. An actual GitHub run with authorized evidence is required for the end-to-end check. |
| Remediation pipeline verification | Pending | Existing approved local remediation remains available. The qualified GitHub patch, validation and independent verification path still needs implementation and live review. |
| Ollama | Passed | Real private response from `qwen2.5:1.5b` and 384-dimensional `all-minilm` embeddings. The browser probe independently recorded structured response support. |
| OpenAI and other hosted providers | Blocked | No live hosted credentials and authorized traffic targets were supplied for verification. The protocol adapter tests and provider definitions are separate from live verification. |
| Custom compatible API | Passed for local contract | Live HTTP exchange with a synthetic compatible responder exercised model discovery, chat streaming and token accounting. A third-party compatible service was outside this check. |
| Agent-level model configuration | Passed for configuration | The browser captured an actual saved Build Agent override. Per-agent model selection comes from tested catalog entries. End-to-end external routing remains pending. |
| AI credential encryption and cross-tenant isolation | Passed | API and real PostgreSQL tests verify write-only credential responses, cross-tenant access denial, and encrypted variable versions. |
| Fallback restrictions | Passed for local contract | Fallback activates only for selected transient errors and checks the explicit project policy before provider submission. Hosted inference using fallback remains unverified externally. |
| Existing automated regression | Passed | Backend tests use real PostgreSQL and the dedicated application, executor and AI identities. Frontend build, unit tests and lint ran locally. |
| GitHub production release and deployment | Pending | Implement backend workload-identity verification tied to approved commit, workflow digest, artifact digest, environment and target. Targets and protected environments require private qualification. |

## Commands and observed results

- `docker compose ... migrate alembic upgrade head` applied migrations through `20261210_14` on the existing PostgreSQL database. `alembic check` reported no new upgrade operations. SQLAlchemy emitted its pgvector reflection warning.
- `docker compose --profile test build api-test` built the test image with `actionlint 1.7.12` and PyNaCl. The linter release digest matched the pinned checksum.
- `docker compose --profile test run ... api-test pytest -q --tb=short` exercised application, provider contracts and regression on the private database. See [test results](TESTING.md#github-actions-and-model-provider-migration).
- `npm run check`, `npm run lint`, `npm test`, and `npm run build` under `apps/web` completed. The frontend unit suite had four passing tests. Vite reported existing chunk-size and mixed-import warnings.
- Loopback Chromium used a synthetic workspace, an Ollama-backed model probe and a real local execution record. The captured run was queued and provides monitoring UI evidence.

## Known limitations and prerequisites

- Require an authorized private repository and branch, App grants for Contents, Workflows, Actions, Pull requests and subscribed webhooks, and a public TLS webhook endpoint. Secret and variable synchronization adds only the permissions needed for the selected destination. Manual dispatch needs an installed workflow on the GitHub default branch. GitHub-hosted compute and artifact usage follow repository plan and billing limits. [GitHub workflow API](https://docs.github.com/en/rest/actions/workflows)
- Dynamic scan subjects, image vulnerability report jobs, optional Snyk and direct deployment jobs are pending. GitHub artifact ingestion supports bounded JSON, CycloneDX projection, JUnit and build archives. SARIF normalization, SPDX retention and explicit coverage reports are outstanding. Scanner advisory freshness is required for qualifying dependency results. Container images with mutable tags are recorded by their resolved digest when used and need registry and tool qualification.
- Repository and environment synchronization does not grant values to generated jobs. Rotation of a GitHub name can affect queued work. Protect GitHub environments, explicitly approve replacement and reconcile remote deletion when revoking a value.
- GitHub deployment credentials stay gated pending a backend authorization grant bound to the immutable release and the exact workflow identity. Existing local deployment evidence remains governed by its prior approvals. GitHub Environment protection rule availability depends on repository visibility and plan. [GitHub deployment protection](https://docs.github.com/en/actions/reference/workflows-and-actions/deployments-and-environments)
- Embedding changes reindex in the background. Scoped exact vector comparison remains a capacity qualification item. Provider availability and prices are based on recorded probes and configured rates. Full external adapter, production and phase acceptance remain open.

Earlier phase acceptance requirements retain their recorded status in [Testing](../TESTING.md). The phase review gate remains in force.
