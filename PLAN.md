# Implementation roadmap

The architecture and Phases 1–6 are approved for implementation. Phase 7 requires explicit approval after Phase 6 review. Finish one implementation phase at a time and report its acceptance results before requesting approval to proceed. [Architecture](ARCHITECTURE.md) defines trust boundaries. [Database](DATABASE.md), [API contracts](API.md), [Design system](DESIGN_SYSTEM.md), [Security](SECURITY.md), [Pipeline](PIPELINE.md), and [AI agents](AI_AGENTS.md) define interfaces and invariants. The implementation stack follows the brief. Direct production rollout, unrestricted network access, and secret-bearing untrusted executions are outside the runner contract. Dynamic security checking uses bounded passive observation of ordinary traffic from a private test environment.

## Phase 1 — Foundation and design system

Deliver the monorepo, FastAPI modular shell, PostgreSQL and Alembic, session authentication, signup, workspace and team management, permissions and a real overview baseline. Set up Vite, React, TypeScript, Tailwind/Shadcn, query client, compact navigation, palette, user profile and theme settings. Add Compose for development, Nginx same-origin routing, health endpoints, CI baseline, local env template and installation commands. Introduce identity/workspace migrations, database scoping, audit and session tests before integration work.

| Gate | Acceptance evidence |
| --- | --- |
| 1A | Documented commands boot the development stack, migrate empty PostgreSQL, and return health/readiness. Repeating provisioning preserves data and applying the latest migration again is safe. |
| 1B | Registration/login/logout, organization creation, invitation and role changes succeed for authorized actors. Invalid credentials, CSRF, revoked access, cross-tenant API queries and writes are rejected. Verify authentication/OIDC with a configured test identity provider where applicable. |
| 1C | Browser tests show light on a fresh account and persistent dark only after it is selected. Verify responsive workspace navigation, keyboard palette, loading/error/empty states and real data or a meaningful empty overview. |

## Phase 2 — Repositories, onboarding steps 1–4, and secrets

Implement GitHub App and GitLab OAuth/scoped token adapters, provider connect flows, repo/branch/commit listing, push/PR/MR webhook verification and durable trigger intents. Add project archive, permissions and settings, resumable drafts, bounded commit detection and editable build settings for the five target languages. Establish the secrets service, schema, versioned variable settings, manual/paste/upload input, preflight variable checks, audit and policy-based read metadata. Provision a dedicated source checkout path. Expose webhook/trigger status according to actual availability; automated run fanout lands in Phase 3.

| Gate | Acceptance evidence |
| --- | --- |
| 2A | Import real public and authorized private repositories on GitHub and GitLab. Verify selected branch, exact SHA, root, commit preview, push and PR/MR delivery. Invalid and replayed deliveries produce no duplicate accepted event. |
| 2B | Detect manifests, frameworks, test runners, Docker/Compose/CI, entry points, commands and required variable hints from fixture snapshots across JavaScript, TypeScript, Python, Java and Go. Persist user overrides, resume a draft and reject path traversal and stale writes. |
| 2C | Manual, pasted and uploaded synthetic variables produce matching metadata and encrypted versions. Duplicate imports fail atomically. Reads, logs, browser storage and audit omit value material. Missing confirmed requirements and risky public prefixes produce actionable field errors. |
| 2D | Integration, variable and configuration scope tests reject wrong user, organization, project and environment. Revoked versions cannot acquire new leases. |

## Phase 3 — Pipeline engine, onboarding steps 5–8, and execution

Deliver canonical graphs, the React Flow builder, Monaco YAML editing and validation, isolated worker claims, SSE event replay, routine test adapters, and attempt-scoped artifacts. Integrate onboarding steps 5, 6 and 8. Step 7 and deployment target verification arrive in Phase 7. Use PostgreSQL as the durable task ledger and Redis for wake-up notifications. Provider dispatch and authorized webhook fanout must be verified before those flows are released.

| Gate | Acceptance evidence |
| --- | --- |
| 3A | Project-specific plans span all supported runtimes. Validate graph changes, reject cycles and policy bypass, and validate native GitHub Actions and GitLab CI YAML. |
| 3B | Real builds, tests, parallel stages, failure propagation, cancellation, timeouts, retry/rerun, duplicate prevention, and worker failure recovery are recorded. |
| 3C | Verify isolated host enforcement, resource limits, cleanup, scoped and expiring variable leases, pinned snapshots, and redaction. |
| 3D | Verify genuine event streaming, reconnection, authorized artifact downloads, and responsive light/dark views. |
| 3E | Verify repository import, deterministic detection, approved configuration, variable readiness, DAG review, policy, and atomic first-run creation. |
| 3F | Verify dispatch and result ingestion on authorized GitHub Actions and GitLab CI, including a self-hosted GitLab Runner. |

## Phase 4 — Defensive security integration

Run Semgrep, Bandit, Gosec, Gitleaks, Trivy filesystem/image, Hadolint, Grype, passive ZAP on private test traffic, and Syft SBOM generation. Support optional Snyk with configured credentials. Persist normalized findings with provenance, restricted original output, deduplication, severity and coverage. Add Security Center, dependencies, secrets and SBOM surfaces, filtering, sorting, assignment, approved reviews and export. Enable mandatory scan/coverage gates from scan results.

| Gate | Acceptance evidence |
| --- | --- |
| 4A | Run supported tools against safe source/dependency/image inputs and private functional traffic. Each supported scanner provides recorded tool version and report digest or a documented unsupported reason. Test pass, findings, missing/incomplete report and tool failure paths. |
| 4B | Parser tests verify CVE/CWE where present, package and version evidence, severity, deduplication without evidence loss, filtered views and export. Synthetic secret matches are redacted and raw evidence access is enforced. |
| 4C | Production policy blocks for unresolved critical evidence and for missing mandatory coverage. An authenticated review cannot activate a sensitive suppression without its required human approval. |

## Phase 5 — Agentic AI, MCP, shared memory and assistant

Implement eight specialized agents with a durable task DAG, provider abstraction, local Ollama and configured external APIs, MCP evidence tools, tenant-scoped pgvector retrieval and memory retention. Provide a contextual assistant with validated progress streaming, evidence links, an event-driven React Flow graph, and investigation history. Keep deterministic preflight and execution independent of AI availability.

| Gate | Acceptance evidence |
| --- | --- |
| 5A — AI provider infrastructure | Verify genuine model connectivity, write-only provider configuration and structured responses. |
| 5B — Multi-agent orchestration | Verify task routing, cooperation, persistent state, interruption recovery and bounded tool use. |
| 5C — MCP and tool integration | Verify the MCP protocol and authorized access to platform evidence. |
| 5D — RAG and shared memory | Verify retrieval, source references, persistence, retention and tenant isolation. |
| 5E — Evidence grounding | Verify source identifiers, uncertainty and rejection of fabricated facts and references. |
| 5F — AI security | Verify secret handling, prompt injection resistance and rejection of unauthorized tools. |
| 5G — AI user experience | Verify the contextual assistant, investigation workspace and event-driven agent visualization in both themes. |
| 5H — End-to-end intelligence | Verify genuine build, test and security investigations with a real configured LLM and actual Phase 3 and Phase 4 evidence. |

## Phase 6 — Intelligent remediation and approvals

Implement evidence-grounded diff proposals, protected-path review, Monaco diff, approval center, async mutation intent, isolated branch, provider PR/MR generation, validation rerun and verification. Complete cross-action policy engine and governance controls. Establish how base changes, altered diffs, reviewer revocation and validation gaps affect outcomes.

| Gate | Acceptance evidence |
| --- | --- |
| 6A | An authorized local model generates a targeted patch from real investigation evidence and a pinned source projection. Insufficient source results in a recorded block. |
| 6B | Deterministic validation enforces the enrolled paths, size, syntax, credential checks, base commit, applicability and runnable tree qualification. |
| 6C | Backend review enforces separation of duties, approval expiry, reviewer authority and immutable bindings. Changed patch, lost scope and stale policy cannot authorize a new action. |
| 6D | Approved patches create isolated local branches and commits. Qualify GitHub and GitLab separately through explicitly authorized private projects, protected branches, and PR/MR evidence. Verify reconciliation after uncertainty. |
| 6E | A validation execution reruns the immutable graph at the actual new commit with the authorized configuration and mandatory policy checks. |
| 6F | Independent verification compares actual stage, test and scanner results. Regressions and coverage gaps leave the issue unresolved or incomplete. |
| 6G | Finding reviews and expiring risk exceptions require authorized approvals. Verified outcomes enter project-scoped memory with evidence provenance. |
| 6H | Remediation dashboard, Monaco diff, Approval Center and before-and-after comparison run against stored facts in light and dark layouts. |
| 6I | Genuine private executions cover build, test, dependency and Dockerfile cases plus rejected, altered, failed and unauthorized paths. Record any external prerequisites and outcomes. |

## Phase 7 — Deployment, registries, CLI and operations

Implement release packaging, provenance and digest publication to AWS ECR/GHCR. Deliver private Docker, Compose, EC2, Kubernetes and enrolled custom targets, runtime secret leases, deployment preflight, health checks, verified links and rollback. Complete configuration history, settings, redeploy, notifications, audit, CLI and authorized runner/registry integrations. Add operational deployment and disaster-recovery procedures.

| Gate | Acceptance evidence |
| --- | --- |
| 7A | For each supported target, record a real authorized connectivity check, verified rollout digest, health outcome and rollback or an explicit external blocker. Failed health or expired approval cannot produce a successful deployment URL. |
| 7B | Publish a verified release and SBOM by digest to each configured registry. Production requires an eligible SHA, prior validation, current secret/policy checks and human approval. Replayed intents do not create a second deployment. |
| 7C | Change a runtime variable, verify version history and audit, then redeploy the same approved artifact when policy permits. Confirm revoked versions cannot be used by an older snapshot or rollback. |
| 7D | Exercise CLI login, project create, repo connect, pipeline generate/run/status, logs follow, security scan, findings/remediation lists and deployment status using the shared authorization contract. |

## Phase 8 — Production qualification and demonstration

Run full automated suites, Playwright, security and accessibility checks, capacity/load, fault injection, backups and restore. Verify complete documentation and deployment scripts. Record measured performance and remaining risks. Use actual pipeline evidence in the private demonstration.

| Gate | Acceptance evidence |
| --- | --- |
| 8A | Backend, UI component, API, migration, auth, tenant, executor, scanner, agent, approval and Playwright checks pass. Capture successful and denied workflows including post-deployment settings, rollback and cross-tenant reads/writes. |
| 8B | Under an initial reference load of 25 simultaneous UI clients and 10 concurrent jobs that the worker pool is sized to run, target p95 under 750 ms for standard read APIs and p95 under 2 seconds from persisted log event to client. Record reference hardware, dataset, queue depth, stalls and measured outcomes. |
| 8C | Restore the backed-up SQL data, artifacts and key access into a test environment. Recover from Redis/worker loss without orphaned attempts or lost committed state. Set a documented production RPO/RTO after measuring the restore, then verify against it. |
| 8D | Verify keyboard and screen-reader navigation, WCAG 2.2 AA criteria applicable to the main flows, reduced motion and responsive layouts at 360, 768 and 1440 px in both themes. |
| 8E | Capture the complete private demo from provider import through detection, real failed runs, evidence-grounded proposal, approval, isolated branch, corrected checks, packaging and verified test deployment. Record immutable versions, report IDs, and timestamps for each step. |

Phase 1 through Phase 6 acceptance results are recorded in [TESTING.md](TESTING.md). The Phase 6 review gate remains in effect. Phases 7–8 require explicit approval. Outstanding production and external qualification carries forward with its original evidence and prerequisites.

## External dependencies and credentials

| Needed by | Prerequisite | Acceptance scope |
| --- | --- | --- |
| Phase 1 | Supported Python/Node and package registries, Docker Engine and Compose, base images, provisioned PostgreSQL/Redis, local TLS or isolated dev edge, bootstrap admin configuration, test OIDC credentials when exercising SSO | Confirm daemon/network availability. Add version pins, local startup steps, and `.env.example` listing platform settings with placeholder values. |
| Phase 2 | GitHub App ID, private key, install target and webhook secret; GitLab OAuth registration or scoped test token and supported webhook authentication; public TLS webhook endpoints or authorized provider access; local wrapping key and staging KMS identity | A private test repository and permitted branch reserved per SCM. No external credentials are needed to review the plan. |
| Phases 3–4 | Dedicated runner/test host, package/image/advisory mirrors or permitted egress, private S3-compatible bucket with scoped credentials, isolated GitLab Runner and preview test network; optional Snyk token | Verify resource limits, durable logs, scanner reports and restricted artifact access. |
| Phase 5 | Local Ollama model and embedding profile, compatible hardware and approved documentation corpus; optional external provider endpoint/key | Paid AI is optional. External model data sharing is organization-controlled. |
| Phase 6 | Explicit SCM branch creation and PR/MR capability for a test integration; reviewer test account | Separate read/install permissions from mutation grants. |
| Phase 7 | GHCR access, AWS ECR/EC2/SSM IAM, enrolled Docker/Compose/custom server, scoped Kubernetes identity, registry and HTTPS/domain setup | Provision approved targets with minimum scope. Use workload identity or short-lived tokens in production. |
| Phase 8 | Reference infrastructure, backup/restore environment, redaction-safe logs and operator access | Release evidence covers the configurations actually tested. |

Update the README with verified commands and configuration once those exist. Keep `.env.example` for platform bootstrap settings. Application variables use the dedicated wizard and settings broker. Maintain all listed Markdown documentation and a phase-by-phase changelog. Record runtime and infrastructure support in the phase that verifies it.

## Phase exit report

Use the repository agreement to report implemented features and exact paths, architectural decisions, verified run/test commands and outcomes, known limitations, external prerequisites, and pending requirements. List gate IDs with passed, failed, blocked or pending status and evidence. Stop at the phase boundary for review.

## Mandatory architecture migration

The [GitHub Actions and bring-your-own-model migration](docs/github-actions-byo-migration.md) adds work across the Phase 2–8 acceptance criteria. Existing results and external blockers remain tracked under their original gates. GitHub Actions is the default for newly connected authorized GitHub projects. The local runner remains available. The model catalog and deterministic CI/CD remain independently configurable.

| Gate | Required evidence |
| --- | --- |
| GH-A | Real App installation and private repository import, actionlint-qualified YAML, immutable workflow review, isolated PR, actual merge and dispatch. |
| GH-B | Hosted and self-hosted runner execution, authenticated lifecycle reconciliation with reruns, completed logs, artifacts and validated test and scanner reports. |
| GH-C | Vault sync and rotation, GitHub environment governance, deployment identity tied to approved commit, workflow, digest, environment and target. |
| GH-D | GitHub execution evidence drives an authorized model investigation and an independently verified, approval-backed remediation PR. |
| AI-A | Catalog, vault and tenant verification for the ten protocol choices, private Ollama and an admitted compatible endpoint. OpenAI requires available approved credentials. |
| AI-B | Tested default and per-agent overrides, explicit allowed and denied fallback, reindexing across embedding dimensions and measured provider usage. |

See the [architecture migration report](docs/github-actions-byo-report.md) for current status. The repository working agreement controls phase advancement.
