# Database design

Proposed PostgreSQL relational schema. Alembic owns schema changes. Apply pgvector in a dedicated migration before creating embedding tables. Domain states use check constraints or reference tables and transition through locked service operations. Public resource IDs use UUIDs; sequence values use bigint. Timestamps use UTC `timestamptz`.

## Relationship map

```mermaid
erDiagram
  ORGANIZATIONS ||--o{ MEMBERSHIPS : grants
  USERS ||--o{ MEMBERSHIPS : belongs
  ORGANIZATIONS ||--o{ PROJECTS : owns
  PROJECTS ||--o{ PROJECT_ENVIRONMENTS : defines
  PROJECTS ||--o{ REPOSITORY_CONNECTIONS : connects
  REPOSITORY_CONNECTIONS ||--o{ REPOSITORY_BRANCHES : tracks
  PROJECTS ||--o{ PIPELINE_DEFINITIONS : defines
  PIPELINE_DEFINITIONS ||--o{ PIPELINE_VERSIONS : revisions
  PROJECT_ENVIRONMENTS ||--o{ CONFIGURATION_VERSIONS : revisions
  PROJECT_ENVIRONMENTS ||--o{ DEPLOYMENT_CONFIGURATIONS : revisions
  PROJECT_ENVIRONMENTS ||--o{ ENVIRONMENT_VARIABLES : declares
  ENVIRONMENT_VARIABLES ||--o{ ENVIRONMENT_VARIABLE_VERSIONS : revisions
  CONFIGURATION_VERSIONS ||--o{ CONFIGURATION_VARIABLE_REFS : selects
  ENVIRONMENT_VARIABLE_VERSIONS ||--o{ CONFIGURATION_VARIABLE_REFS : pinned_by
  PIPELINE_VERSIONS ||--o{ CONFIGURATION_VERSIONS : selected_by
  CONFIGURATION_VERSIONS ||--o{ PIPELINE_RUNS : drives
  PIPELINE_RUNS ||--o{ STAGE_RUNS : schedules
  PIPELINE_RUNS ||--o{ DEPLOYMENTS : authorizes
  PIPELINE_RUNS ||--o{ SCANNER_REPORTS : produces
  SECURITY_FINDINGS ||--o{ FINDING_OCCURRENCES : observed
  SCANNER_REPORTS ||--o{ FINDING_OCCURRENCES : supports
  AI_AGENTS ||--o{ AGENT_RUNS : executes
  AGENT_RUNS ||--o{ REMEDIATION_PROPOSALS : proposes
  CONFIGURATION_VERSIONS ||--o{ APPROVAL_REQUESTS : governs
```

## Identity, repositories, and governance

Tenant-scoped tables carry `organization_id`. Project-scoped tables also carry `project_id`. In the tables below, parent references are scoped foreign keys unless explicitly described as global.

| Table | Fields, relationships, and constraints |
| --- | --- |
| `users`, `user_preferences` | Global user ID, unique normalized email, password hash and account state. One preference row per user with theme default `light`. |
| `auth_identities`, `sessions`, `api_tokens` | Global identity maps unique issuer and subject to user. Store hashed opaque session/token verifiers, expiry, revocation and last use. Scoped CLI tokens also reference organization and have bounded capabilities. |
| `organizations`, `memberships`, `invitations` | Unique organization slug. Unique organization/user membership with role and state. Invitations store normalized recipient, token hash, intended role, expiry, acceptance and revocation. |
| `projects`, `project_memberships` | Unique project slug within organization, lifecycle, and audit timestamps. Membership overrides or restrictions reference an active org membership and cannot expand its underlying capability ceiling. |
| `integration_credentials`, `provider_connections` | Tenant service credential purpose, provider, ciphertext, wrapped key, key ID, crypto version, rotation, scope and revocation. Connection records bind the provider and approved host/installation, store external ID, capabilities and connection health. |
| `repository_connections`, `repository_branches` | Project/provider connection plus external repo ID, root, default branch, and status. Unique project/provider/repo binding. Unique branch name per repository, latest observed SHA and sync timestamp. |
| `repository_webhooks`, `webhook_deliveries`, `pipeline_triggers` | Verified connection, hook ID, credential ref, event subscription, replay status, unique provider delivery ID within hook. Triggers bind events/branches to a project/environment and current committed configuration. |
| `onboarding_drafts`, `configuration_drafts`, `detection_reports`, `preflight_checks` | Draft owner, revision, status, authorized repo binding, desired config and last step. A finalized onboarding draft references its first run and configuration. Detection binds repo SHA and root, tool version and provenance metadata. Preflight binds input digest and version, evidence, expiry and actionable issues. User overrides are explicit. |
| `security_policies`, `security_policy_versions`, `policy_evaluations` | Organization floor and project restrictions, immutable typed rule version, action outcome, failed rules and evidence refs. Production and sensitive action evaluation binds current policy and exact input digest. |
| `approval_requests`, `approval_decisions` | Action kind and typed scoped subject, optional configuration/run refs when applicable, immutable input digest, risk, requestor, review rules, expiry and state. Decisions capture reviewer, justification, timestamp, rule version and evidence. Lock request rows for transitions and record a separate effect intent. |
| `notifications`, `audit_logs` | Recipient, event, state, and read timestamp. Append-only domain audit with actor/service, scoped object, action, outcome, timestamp, correlation ID and sanitized metadata. |

## Environment and configuration history

| Table | Fields, relationships, and constraints |
| --- | --- |
| `project_environments` | Named environment with kind `development`, `preview`, `testing`, `staging`, or `production`. Unique project/name, lifecycle and protection level. |
| `environment_variables` | Unique environment/name with case-sensitive identifiers, current version pointer, provenance, timestamps and archived state. No plaintext value columns. An auto-detected requirement without a value can exist as a declaration. |
| `environment_variable_versions` | Immutable payload keyed by variable and monotonic version. Stores encrypted value, wrapped key, wrapping key ID, nonce and algorithm version, sensitivity, build/runtime flags, required flag, creator and creation time. Declarations without values have null ciphertext. Revocation is modeled as a monotonic state on eligible references or a separate revocation record. A generated digest must use opaque version IDs and metadata without hashing low-entropy secret values for external exposure. |
| `deployment_targets`, `deployment_configurations` | Enrolled target with adapter type, approved identity, environment and revocation. Immutable per-environment configuration versions pin target, registry, domain, health policy, port, resource limits, strategy, rollback config and credential references. A connectivity check is time limited and digest bound. |
| `environment_domains` | Environment, normalized hostname, enrollment state, ownership and TLS verification timestamp. An active binding is unique per edge gateway. Configuration versions pin the validated binding when used. |
| `configuration_versions` | Immutable project/environment version with reviewed repo/branch/commit as observed at publication, detection report, build/runtime settings, pipeline version, effective policy refs, deployment config revision, agent permission version, snapshot digest, and creator. Each run pins its own resolved source SHA. The first wizard run must match the reviewed SHA. |
| `configuration_variable_refs` | Maps a configuration version and variable to its exact secret version. Scoped FKs include environment and stable variable ID. Reject duplicates, cross-environment refs and refs to unavailable versions at commit. |
| `secret_access_policies`, `secret_access_policy_versions` | Scope by consumer identity, environment, permitted variables, purpose, visibility classification, trust profile and stage or target. Store version and expiry. Default-deny. |
| `secret_leases`, `secret_audit_logs` | Store opaque lease hash, job/attempt or rollout, version refs, audience, purpose, expiry, consumption and revocation. Audit actor/worker, action, references, result and timestamp. Values and reversible encodings are absent. |

A draft update validates its expected revision. Finalization locks the draft and relevant current pointers, checks fresh preflight and role, allocates the next immutable version per environment, creates the first pipeline run, and inserts an outbox row in one transaction. Auto-triggered runs pin the published configuration selected by the trigger and the authorized event SHA. Existing runs and deployments keep their original versions. Rotation changes the current pointer. Revocation prevents further access for existing snapshots, including retries and rollbacks. Retention must preserve referenced versions or mark historical snapshots as ineligible for execution before destroying value material.

## Pipelines, releases, and evidence

| Table | Fields, relationships, and constraints |
| --- | --- |
| `pipeline_definitions`, `pipeline_versions` | Project and repository association, name and lifecycle. Immutable sequential version, typed DAG JSON, schema version, exporter compatibility and SHA-256 digest. |
| `pipeline_runs`, `stage_runs`, `stage_attempts` | Run pins pipeline/configuration version, exact SHA, resolved ref, trigger, retry ancestry, requester and status. One planned stage per run/node ID. Attempts are numbered, timestamped and fenced by a lease epoch. |
| `run_events`, `execution_logs`, `outbox_events`, `operation_intents` | Run event sequence unique per run. Log chunk sequence unique per attempt with line timestamps and safe levels. Outbox persists message, delivery attempts and publish status. Intents store idempotency/fencing data and provider operation IDs before side effects. |
| `idempotency_records` | Unique organization/principal/operation/key, safe input fingerprint, result reference and expiry. Write it with the corresponding state transition. Reconfirm resource access before returning a replayed result. |
| `test_results`, `scanner_reports`, `artifacts` | Parser version and report digest, counts, coverage units, tool version, exit classification, original report artifact ref and attempt provenance. Artifacts record unique object key, checksum, media type, size, retention, classification and tenant scope. |
| `security_findings`, `finding_occurrences`, `finding_reviews` | Canonical fingerprint unique within project and relevant scope; severity, scanner/rule, identifiers, package/path and installed/fixed versions. Occurrences store tool-specific evidence, observed revision and timestamp. Reviews record assignment, false-positive and risk decisions with justification, expiry and approval. |
| `releases`, `deployments`, `deployment_observations` | Immutable source/artifact/image digests, SBOM and attestation refs, published registry ref and provider ID. Deployment pins release, environment and exact configuration, request/approval, previous deployment and rollout identity. Record immutable health attempts, status, timestamps and verified URL. |
| `ai_agents`, `agent_permission_versions`, `agent_runs`, `agent_tool_calls` | Agent catalog, tenant/project permission versions, task, trigger, model and schema versions, state, duration, sanitized inputs/outputs and evidence. Tool calls record permitted name, scoped input summary, result reference, status and duration. |
| `memory_documents`, `agent_memory` | Tenant/project-scoped origin, checksum, classification, retention, text chunks, offsets, embedding profile and vector data. Every evidence reference identifies the source version and its access path. |
| `remediation_proposals`, `remediation_patches`, `remediation_attempts` | Proposals pin investigations and original execution evidence. Patches store the base, checksum and validation. Attempts bind the approved commit to verification and validation execution. |

## Isolation, indexes, and migrations

- Build composite unique keys on scoped parents and use matching scoped FKs. For environment-scoped resources include the environment in those keys. Use enforcing RLS with default-deny policies for protected business tables, transaction-local actor/tenant context with connection pools, and narrow service identities. Broker and worker ingress use separate DB grants. Keep unrestricted migration roles offline from the runtime. [PostgreSQL row security](https://www.postgresql.org/docs/18/ddl-rowsecurity.html)
- Index organization/project/time and environment/time for histories, status plus tenant for queues/findings, provider external IDs for webhook lookup, run event/log cursors, policy expiry, and pending outbox claims. Store event and log retention timestamps and introduce partitioning only after load tests justify it.
- Use exact cosine search initially with scoped filtering, then measure an index per embedding profile. Fix vector width for each configured profile and re-embed into a versioned profile when it changes. Validate retrieval isolation and recall under tenant filters before enabling an approximate index. [pgvector index and filtering reference](https://github.com/pgvector/pgvector)
- Seed global reference data and policies with explicit migrations. Verify clean provisioning, upgrade from the previous phase, restore, role grants, real pool scope reset, cross-tenant write rejection and policy plans. Prefer expand/contract changes for live rollouts.

## Phase 1 migration

Revision `20261210_01` creates users, preferences, browser sessions, organizations, memberships, invitations, project records and append-oriented audit logs. It forces RLS on workspace data and personal preferences. PostgreSQL receives transaction-local actor and organization context. The runtime role has explicit table and column grants and cannot bypass RLS. Invitation token and membership lookup helpers use fixed search paths and have restricted execution grants. The later environment, pipeline, evidence and vector schemas remain in their scheduled phases.

## Phase 2 repositories and configuration

Revision `20261210_02` adds provider connections, repository links, detection reports and services, onboarding drafts, project memberships, project environments, environment variables and versions, secret audit, configuration snapshots and variable-version references, plus webhook receivers and deliveries. Scope-aware composite foreign keys protect project and environment relationships. Project administrators can restrict a project to selected members while preserving workspace owner and administrator access. Project-associated audit records share the project's visibility.

Detection and configuration rows are append-oriented. Variable payload and metadata versions are immutable. Revocation updates only the revocation timestamp and applies to every version that shares the same sealed value. Deletion appends a tombstone and revokes prior values. Scope is checked in the API and through forced PostgreSQL RLS. The webhook receiver lookup and receipt insert use narrowly scoped database functions for the signature-verified public ingress. Receipts enforce uniqueness for both receiver/delivery ID and receiver/body digest.

Revision `20261210_03` adds reversible project archival. An archived project remains readable to authorized members. The API blocks new configuration changes and secret writes, and the receiver function suspends webhook intake. Existing evidence and version records are preserved.

## Phase 3 migration

`20261210_04` adds `pipeline_definitions`, `pipeline_versions`, `pipeline_stages`, `pipeline_stage_dependencies`, `execution_policies`, `pipeline_runs`, `stage_runs`, `stage_attempts`, `execution_workers`, `execution_secret_leases`, `execution_events`, `execution_logs`, `execution_test_results`, and `execution_artifacts`.

Pipeline versions and graph records use composite organization and project keys. Execution rows reference the exact configuration, environment, pipeline version, and policy row. The unique project and idempotency-key pair protects initial execution and rerun creation. Artifact and log rows link to the exact run, stage, and attempt through scoped foreign keys. Events and log cursors come from the same run-local monotonically increasing sequence. Tests and artifacts preserve attempt history across retries.

The browser database role is restricted by forced row security and project visibility. The separate worker broker role has access to execution tables and two narrow authorization functions. Its caller cannot read environment value ciphertext through arbitrary queries against the environment table. Configurations and variable references continue using the additive Phase 2 schema. The runtime migration does not rewrite Phase 1 or Phase 2 data.

## Phase 4 scanner evidence

`20261210_05` adds `security_scan_reports`, `security_findings`, and `security_observations`. Scan reports are keyed to the existing tenant, project, run, stage, and single attempt. Findings use a project-scoped fingerprint. Each report adds a distinct observation, preserving scanner provenance when compatible advisory, package, and installed-version records are correlated. When multiple results in one report share a fingerprint, the observation retains the highest-severity result and includes the other sanitized entries in `additional_occurrences`. Open and in-review findings remain unresolved.

`20261210_06` adds `organization_scan_policies` with optimistic policy revision and workspace manager ownership. `20261210_07` adds the digest of an admitted scan subject to the report. Forced RLS extends to the new tables. The browser role reads through organization and project scope. Scoped developers can initiate audited review, and the worker-broker database role writes admitted scanner evidence.

## Phase 5 investigation and knowledge records

Migration `20261210_08` enables pgvector on PostgreSQL 18 and adds the Phase 5 ledger. The Compose service uses an equivalent PostgreSQL major version with the vector extension and retains the existing PostgreSQL volume. Migration role provisioning adds the narrowly granted `devsecops_ai` identity.

| Relation | Records |
| --- | --- |
| `ai_settings` | Workspace profile revision, encrypted key envelope, activation principal, automatic analysis start time, provider health |
| `ai_investigations` | Project-scoped request, run and finding references, trigger, lease fence, attempts, timestamps, validated report and usage |
| `ai_tasks` | Specialized agent, dependencies, durable task state, validated output, timestamps and usage |
| `ai_events` | Ordered execution, tool, audit, validation and usage events |
| `ai_evidence` | Stable evidence identifiers, originating tools, scoped source pointers and allowlisted facts |
| `ai_conversations` | Owner, project, optional run and related assistant investigations |
| `ai_documents` | Project collections, versioned chunks, source references, expiry, embedding model and 384-dimensional vector |

Composite foreign keys carry organization and project scope through jobs, tasks, citations and conversations. All new relations enforce row security. Conversation rows and related evidence are visible to their requester. The trusted AI worker role is limited to the ledger and uses separately scoped application-role transactions for source data. The vector column has an HNSW index and the text column has a GIN keyword index.

## Phase 6 ledger

Revision `20261210_09` adds `remediation_proposals`, `remediation_patches`, `remediation_approval_policies`, `remediation_approvals`, `remediation_decisions`, `remediation_attempts`, `remediation_finding_reviews`, and `remediation_events`. The scoped foreign keys carry organization and project. Patch versions, bindings, decisions, review records and events are append-only through the application role. Attempts record the capability expiry, local branch and commit, validation-run relationship and independent verification. The executor may append verified memory documents through its limited PostgreSQL grant. [Phase 6 report](docs/phase6-remediation.md)

## GitHub workflow, execution and model catalog migrations

| Revision | Additions and preservation |
| --- | --- |
| `20261210_12` | Adds repository `execution_provider` with a local default for existing records. `github_workflow_revisions` binds approved YAML and hashes to a project, repository and pipeline version. `github_executions` tracks GitHub run ID, attempt, pending action and reconciliation cursor under the scoped platform run. Review inputs are immutable. The broker can update only delivery state on its authorized bound execution. |
| `20261210_13` | Adds `ai_model_providers`, `ai_project_sharing` and `ai_settings.routing`. Catalog credential AAD contains organization and provider configuration IDs. Existing default profiles can be restored after selecting a catalog entry. `ai_documents.embedding` accepts variable dimensions and existing vectors retain their original model identifier. New spaces use a provider/revision/model/dimension fingerprint in `embedding_model`. Existing keyword and project filters bound retrieval during reindex. |
| `20261210_14` | Adds `github_variable_synchronizations` with composite FKs for organization, project, environment and variable version, plus repository and connection bindings. Rows retain successful write receipts and no value material. |
| `20261210_15` | Adds `provider_connections.{webhook_secret, installation_meta}`, `github_app_deliveries` for signed App webhook deduplication, `github_executions.{last_event_at, rate_limited_until}` for out-of-order and rate-limit protection, `github_variable_synchronizations.remote_deleted_at`, `delivery_authorizations` with `oidc_jti_digest` anti-replay and immutable deployment binding, `GRANT UPDATE (started_at)` on `delivery_deployments` for `devsecops_app`, and `SECURITY DEFINER` SQL functions for App webhook lookup, remote run enrollment, poll scheduling, and OIDC/lease lookup. |

PostgreSQL RLS scopes browser reads and writes, while reconciliation and inference workers use their dedicated database roles. Embedding downgrade to a fixed 384-dimensional column clears derived incompatible vectors and preserves documents. Existing vector ANN indexing is replaced by scoped exact comparison until per-space indexing is qualified.
