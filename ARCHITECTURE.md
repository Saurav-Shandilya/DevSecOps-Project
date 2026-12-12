# Architecture

The architecture was approved before Phase 1. [PLAN.md](PLAN.md) controls implementation order.

## Initial workspace inspection

The workspace is an initialized Git repository on `master` with no commits or tracked application files. No dependency manifests, runtime configuration, or repository-level instructions were present. Git, Python, Node.js, npm, and the Docker client were discoverable. Docker daemon access, container pulls, external accounts, and service connectivity were outside this planning check.

## Architecture and trust boundaries

Use a modular FastAPI control plane in a monorepo, with independent execution and secret services. Keep the infrastructure small for local development and allow separate worker pools, APIs, event relays, and deployment controllers to scale independently. PostgreSQL owns durable business and execution state. Redis and Celery handle delivery and wakeups; dropping Redis state can delay work but must be recoverable from PostgreSQL.

```mermaid
flowchart LR
  WEB[React dashboard] --> EDGE[Nginx TLS edge]
  CLI[CLI] --> EDGE
  SCM[GitHub and GitLab webhooks] --> EDGE
  EDGE --> API[FastAPI control plane]
  API --> PG[(PostgreSQL and pgvector)]
  API --> AI[Agent orchestrator]
  AI --> EVID[Scoped evidence tools]
  EVID --> PG
  AI --> LLM[Ollama or configured model provider]
  PG --> RELAY[Outbox and event relay]
  RELAY --> REDIS[(Redis and Celery)]
  REDIS --> COORD[Execution coordinator]
  COORD --> RUN[Isolated worker pool]
  COORD --> SEC[Secrets broker]
  SEC --> KMS[Wrapping key provider]
  SEC --> RUN
  RUN --> STORE[(Private S3-compatible storage)]
  RUN --> INGEST[Authenticated worker ingress]
  INGEST --> PG
  COORD --> DEP[Scoped deployment controller]
  SEC --> DEP
  DEP --> TARGET[Authorized deployment target]
```

| Responsibility | Owner and interface |
| --- | --- |
| Identity and workspaces | Identity module owns users, sessions, OIDC, memberships, invitations, project access, and theme preference. A common request context carries the actor, selected organization, and capabilities. |
| Source control | GitHub and GitLab adapters own authorized repository metadata, ordered commit lists, immutable revision lookup, webhook registration and intake, and approved PR/MR operations. Provider-specific details stay at the adapter boundary. |
| Onboarding and configuration | Owns versioned drafts, detector results, variable declarations, pipeline and environment settings, preflight checks, and final configuration snapshots. |
| Policy and approvals | Evaluates versioned organization and project policies. Owns decision traces, human approvals, scoped execution grants, revocation, and apply-time checks. |
| Pipeline orchestration | Validates the canonical DAG, schedules ready stages, records transitions and attempts, handles cancellations and recoveries, and publishes run events. Exports CI YAML through separate renderers. |
| Execution coordinator | Leases stage work, delegates to sandboxed checkout/build/test/scanner pools, and verifies worker identity and result provenance. Sandboxes receive one limited job and use narrow worker ingress for logs, metadata, and artifacts. |
| Secrets service | Sole application service able to unwrap secret values. Owns versioning, write-only submissions, consumer policy, short-lived leases, audit, revocation, and rotation. Accepts narrowly scoped identities from the edge, coordinator, and deployment controller. |
| Security, artifacts, and reports | Owns scanner adapters, findings normalization and verification, evidence provenance, test results, SBOMs, encrypted report retention, and download authorization. |
| Intelligence | LangGraph orchestration, provider adapters, evidence retrieval, MCP tools, model access policy, RAG, memory, analysis, and remediation proposal generation. The mutation executor lives in remediation and requires a human approval. |
| Release and deployment | Validates digests and provenance, publishes approved artifacts, and dispatches deployment or rollback through target-specific adapters. Owns recorded health and verification status. |
| Notifications and audit | Projects safe business events into notifications and append-oriented audit. Uses durable status and event records for WebSocket replay and dashboard reporting. |

## Proposed repository layout

| Path | Ownership |
| --- | --- |
| `apps/web/` | Vite and TypeScript, React Router, Tailwind/Shadcn, Lucide, Motion, TanStack Query, Zustand, React Flow, Recharts, Monaco, and xterm.js |
| `services/api/` | FastAPI, Pydantic, SQLAlchemy, domain modules, REST, WebSocket, and user authorization |
| `services/worker/`, `services/secrets/`, `services/deployer/` | Execution coordinator and adapters, broker and key providers, and privileged deployment adapters with separate service identities |
| `packages/contracts/`, `packages/cli/` | Versioned OpenAPI/event/job contracts, generated web client, and Python CLI |
| `infra/`, `migrations/`, `tests/`, `examples/` | Compose, Nginx, production deployment definitions, Alembic migrations, integration/Playwright suites, and labeled private demonstration |

The same origin serves SPA, REST, and WebSocket traffic. TanStack Query owns remote state; Zustand owns transient UI preferences and graph/editor interaction. Drafts and committed configuration belong to the server. REST and asynchronous events carry versioned schemas. CLI authentication and API authorization share the browser's server-side capability rules.

## Repository import and onboarding

1. **Import repository.** Bind an authorized provider connection and external repository ID, verify branch access, resolve the exact commit SHA, validate a relative root directory, and show commit preview. Import an existing repository or open an existing platform project without creating duplicates.
2. **Detect project.** Inspect a bounded commit snapshot in an isolated checkout. Detect JavaScript, TypeScript, Python, Java, or Go and record manifests, frameworks, entry points, test runners, Dockerfile, Compose, workflows, commands, and environment variable names with file and line references. Inspect declared templates and syntax patterns with bounded parsers. Exclude actual dotenv files, private keys, and credential paths from intelligence. Treat dynamic lookups and ambiguous roots as unresolved hints. Store user overrides and detector provenance separately.
3. **Configure build.** Capture project name, framework preset, root, install/build/test/start commands, output directory, port, runtime, Dockerfile path, and timeout. Validate normalized relative paths and runner compatibility. A root or revision change invalidates dependent detection and preflight results.
4. **Configure variables.** Save values immediately through the broker; the resumable draft retains metadata and version references. Parse manual, pasted, and uploaded input without variable expansion, shell evaluation, or persisted upload files. Distinguish detected from confirmed requirements and show scope, build/runtime availability, configured/missing state, and client-exposure warnings. An authorized user may confirm the step is unnecessary when required variables are absent. See [SECURITY.md](SECURITY.md).
5. **Review pipeline.** Generate a typed DAG from detected capabilities and policy. Make optional stages editable and mandatory stages visible and locked. Evaluate effective policy and runner/adaptor capabilities before accepting edits.
6. **Configure security policies.** Show inherited rules, configurable project restrictions, severity and coverage thresholds, mandatory checks, retry ceilings, remediation permissions, branch protection, approval rules, and the reason each rule can block progression.
7. **Configure deployment.** Select development, preview, testing, staging, or production and an authorized Docker, Compose, EC2, Kubernetes, or custom server adapter. Capture registry, domain, port, health path, CPU/memory, strategy, and rollback. Test scoped identity and target connectivity through the deployment controller using a read-only, expiring preflight bound to the exact target revision.
8. **Review and start.** Render metadata only. Confirm the reviewed commit, configuration revision, target, agent permissions, and expected approval gates. Accept a revision precondition and idempotency key. In one transaction, validate the server-side preflight and references, freeze an immutable configuration, create the run, and write its outbox event. A changed revision, stale check, missing requirement, or lost permission blocks execution and returns actionable errors. Required approvals are enforced again at their stage.

Onboarding remains resumable across refreshes and user sessions. Server-side progression is derived from current draft validity. The planner can explain deterministic findings such as a missing `DATABASE_URL`, and validation works with AI disabled. Concurrent edits use revision preconditions and explicit conflict resolution. Finalizing a draft records its run and closes it to further starts, even if a different idempotency key is supplied. Variables, settings, and target configuration are editable after deployment. Those edits create new revisions. A redeployment may use a verified existing artifact only when changed configuration is runtime-only and compatible with its release manifest. Build input changes require a new build and validation. Historical runs retain the original references. Revoked secret versions are ineligible for new leases.

## Execution, remediation, and deployment

- Run all repository commands outside the API, AI, broker, and deployment services. Use separate trusted checkout, sandbox, result capture, and upload roles. Read-only scanner jobs may run alongside build and tests. Save exact source SHA, stage plan, policy version, tool versions, and artifact/report digests.
- Persist plan, attempts, events, approvals, and side-effect intents. Use a transactional outbox, fenced claims, heartbeat leases, and resumable stages. Store log chunks and event sequences independently so reconnects can replay from a durable cursor.
- Provide read-only evidence to agents. On approved fixes, the mutation service verifies the proposal digest, expected base, protected paths, branch scope, and current permissions before opening a dedicated branch and PR/MR. Verification runs on the actual remediation revision. Deployment follows the environment's allowed branch and artifact rules; protected environments use a release from an authorized protected revision.
- Release by immutable digest. The deployment controller checks current policy, action-specific approval, current secret access, and target trust before applying. An authorized deployment adapter performs idempotent rollout and recorded health checks. Publish a deployment URL only after successful verification. Rollback references a recorded known-good digest and an allowed configuration snapshot and follows the environment's approval policy.
- GitHub Actions and GitLab CI exports provide portable build/check DAGs. Managed entry points handle platform approvals and privileged deployment. Self-hosted GitLab Runner integration requires a dedicated isolated worker pool with protected runner identity. Third-party jobs cannot assert that a managed stage passed by submitting an arbitrary report.

## Infrastructure and delivery choices

| Decision | Rationale |
| --- | --- |
| Modular monolith for control-plane business modules | Keep approvals, run creation, version pinning, and audit atomic. Split execution, secret unwrap, and deployment where differing privileges justify process isolation. |
| PostgreSQL with domain constraints and RLS | Use database scope as defense in depth. The runtime roles will neither own protected tables nor hold `BYPASSRLS`. [PostgreSQL row security](https://www.postgresql.org/docs/18/ddl-rowsecurity.html) |
| Celery and Redis with PostgreSQL outbox | Accept at-least-once delivery. Keep deduplication, cancellation, retries, and recovery under application control. |
| Isolated execution and private object storage | Keep control-plane and deployment credentials away from untrusted code. Local Compose develops control-plane components. Real jobs require an explicitly configured worker, including on a dedicated local test host. |
| Start with local Docker or Compose delivery, then AWS and Kubernetes | Reuse the same release, attestation, environment, and approval contract while validating each adapter against a real authorized target. Custom servers use an enrolled target adapter with fixed operations. |
| Ollama as an optional local AI provider | Core operations stay usable without a model. External adapters require explicit tenant configuration and data-sharing policy. |

Use same-origin TLS, private service networks, least-privilege workload identities, and separate development and production credentials. Use structured telemetry, request/run correlation, queue depth and lease expiry monitors, and backup/restore drills for PostgreSQL, object storage, and key availability. Production deployment definitions use independently provisioned PostgreSQL, Redis, object storage, KMS, and isolated runner pools. Exact component versions and the compatibility matrix will be pinned with their first implementation and checked by CI. [Delivery dependencies and verification](PLAN.md)

## Phase 1 implementation

The working Compose environment serves the React application and FastAPI via Nginx on one loopback HTTPS origin. A one-shot Alembic service owns migrations. The restricted API accesses PostgreSQL and Redis on a private data network. There are no job workers or execution routes in this phase. Nginx preserves WebSocket upgrade handling for future streams.

The API provides identity, profile/preferences, workspace membership and invitations, project registration, scoped search and recent audit events. Browser state is a TanStack Query cache with an account-backed theme. Only the theme is written to localStorage. The project import page previews all eight onboarding steps and can create a project record. It identifies source integration and execution as upcoming.

## Phase 2 implementation

The control plane retains tenant and resource authorization, optimistic draft revisions, project membership checks, endpoint validation, metadata writes, and transactional configuration publication. Repository acquisition uses a separate source container with bounded CPU, memory, process count, request timeout, and archive size. It calls fixed provider hosts for metadata, branches, commits, and the exact commit archive. The detector streams tar entries in memory, rejects traversal and oversized snapshots, ignores links, and never invokes Git hooks, package managers, or repository programs. Provider redirect handling drops authorization headers on approved GitHub archive redirects.

A separately authenticated vault has the only development wrapping key. Its API caller can seal values and verify webhook signatures. The source workload has a separate identity for redeeming sealed integration and webhook registration material. Application variable values have no redemption route in Phase 2. PostgreSQL stores authenticated ciphertext, immutable versions, environment metadata, and value-free audit. Production uses a private identity-aware transport and an operator-provisioned key provider in place of the development wrapping key. [Repository setup](REPOSITORIES.md)

The wizard saves four steps before publishing an environment-specific snapshot. Changes to the selection invalidate its detection and build state. Each published snapshot binds the repository, branch, exact commit, detection report, build settings, and scoped variable-version references. Verified push and PR/MR events are deduplicated and stored for Phase 3 dispatch. Pipeline dispatch and execution follow in Phase 3.

## Phase 3 control and execution planes

The public FastAPI process handles graph and policy versions, atomic configuration and execution publication, tenant-authorized queries, and SSE replay. It has no runner enrollment tokens, Docker socket, or application-value unwrap credential. PostgreSQL is the durable scheduler ledger. Redis carries bounded wake-up notices and can be rebuilt without losing runs or stage attempts.

Compose adds a separate worker broker with a non-superuser, non-BYPASSRLS database role. The role can reconcile and claim execution-plane records. Two constrained database functions retrieve source authorization and envelopes bound to a live pinned secret lease. The broker has narrowly scoped source and vault service identities. User tokens and enrollment credentials never enter the sandbox. The host worker uses outbound HTTPS, pins the locally inspected runtime image ID, and passes only the selected repository archive and stage inputs into the job. Run state and streamed logs survive broker restart.

Local development stores small authorized artifacts in PostgreSQL with checksums and retention. This is a bounded adapter for the Compose demonstration. A private S3-compatible production adapter, object lifecycle, and capacity verification remain pending. The local architecture uses durable PostgreSQL claims and Redis notifications in place of Celery. SSE carries cursor-based event replay over the existing same-origin TLS edge.

## Phase 4 security execution

Scanner selection extends the immutable graph with independent stages after checkout. The worker reuses the isolated execution boundary, timeouts, and lease fencing without invoking repository build commands for scanner jobs. It accepts public advisory snapshots and optionally binds a reviewed archive to the organization, project, and exact commit. It reports scanner version, content database freshness, ruleset fingerprint, image identity, and target digest.

A worker report flows through a bounded parser into project-scoped observations. Security views query these records and keep historical evidence when findings correlate. Workspace scan minimums combine with project policy, and the scheduler considers real coverage and severity before scheduling packaging.

The broker checks effective scan policy again at packaging completion. It queries unresolved critical findings within the production run's organization and project before creating a packaging inventory. The signed-off deployment workflow is a later phase.

## Phase 5 investigation services

The public API owns AI settings and investigation requests. A private worker claims durable PostgreSQL investigation rows with a dedicated ledger identity. It opens scoped application-role transactions for evidence reads and uses the original requesting principal to recheck permissions. The worker has access to the internal model gateway and evidence registry. Existing execution and provider infrastructure stays in its original trust domains.

The gateway is the only AI service with provider egress and the AI vault redemption identity. Ollama can run on the dedicated model network. Hosted traffic uses fixed provider paths and operator-approved origins. The internal registry and authenticated MCP endpoint share the same bounded tool implementations. The task graph and browser stream use persisted events. [Agent flow and tool matrix](AI_AGENTS.md)

## Phase 6 remediation boundary

The public control plane authorizes a scoped action and binds the approval to its immutable inputs. The isolated writer accepts that internal authorization, uses an ephemeral Git object projection to validate the patch and changes only a newly allocated namespaced ref in a private bare repository. The runner broker supplies the immutable validation archive. The enrolled worker independently checks its archive digest and executes the original pipeline graph. The approval ledger and verification process persist outcomes for the workspace and project memory. [Phase 6 report](docs/phase6-remediation.md)

## GitHub Actions and model-provider architecture

GitHub Actions is the preferred execution provider for newly authorized GitHub projects. The platform owns graph generation, immutable workflow review, policy, evidence normalization and approval. Existing projects retain their stored local behavior until a manager changes the project preference. GitLab and fixture execution retain their existing paths.

```mermaid
flowchart LR
  Browser[Platform dashboard] --> API[FastAPI control plane]
  API --> Ledger[(PostgreSQL execution, policy and approval ledger)]
  Ledger --> Broker[Execution broker and GitHub reconciler]
  API --> Source[Private SCM service]
  Broker --> Source
  Source --> Vault[Encrypted vault]
  Source --> GitHub[GitHub App and Actions API]
  GitHub --> Runners[GitHub-hosted or enrolled self-hosted runners]
  GitHub -->|Signed App and repo webhooks| API
  Runners -->|Job state, SARIF/SBOM/JUnit and OIDC JWT| API
  Runners -->|Job state and artifacts| GitHub
  Ledger -->|Scoped SSE| Browser
  Broker --> Local[Isolated local worker]
  Ledger --> Security[Normalized Security Center]
  Ledger --> Agent[Agent worker and bounded MCP tools]
  Agent --> Gateway[Private model gateway]
  Gateway --> Vault
  Gateway --> LocalAI[Ollama / LM Studio: same host, private net, tunnel]
  Gateway --> HostedAI[Hosted model endpoints with project permission]
  Agent --> RAG[(Versioned pgvector memory)]
```

A GitHub workflow revision links the repository ID, App connection, target branch, reviewed base commit, prior blob, generated digest, runner selection and effective policy. The source service requests short-lived installation tokens scoped to the exact repository and operation. A workflow write creates an isolated Git ref and opens a pull request after verifying that the approved workflow is the only change. A later dispatch requires the installed blob and pinned branch HEAD to match. Signed GitHub App webhooks (`/webhooks/github/app/{connection_id}`) auto-enroll externally pushed/PR runs cleanly via `github_enroll_remote_run` with delivery deduplication and out-of-order protection. The execution broker persists the submission claim before contacting GitHub, reconciles missed events and ambiguous dispatches, and normalizes SARIF/JSON/JUnit/SBOM/coverage artifacts with symlink/traversal ZIP guards. Production deployment jobs exchange GitHub Actions OIDC JWTs at `POST /deployments/github/authorize` against backend-bound approval, workflow blob, commit SHA, release/artifact digest and single-use `jti` anti-replay before receiving a short-lived deployment lease. Repository administrators with independent out-of-band cloud credentials remain an external trust boundary. [GitHub workflow API](https://docs.github.com/en/rest/actions/workflows)

The AI catalog adds encrypted per-provider credentials, agent-specific routing and separately selected embedding models. The gateway binds the socket to a checked address, preserves TLS server identity, denies redirects and rejects cloud metadata destinations. Hosted inference and indexing require recorded project sharing permission. Vector queries compare only matching model spaces with compatible dimensions. The migration preserves prior profile and memory data. [Migration plan and rollout](docs/github-actions-byo-migration.md)
