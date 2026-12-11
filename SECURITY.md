# Security, secret handling, and governance

These controls are proposed for implementation.

## Authorization

| Role | Default capabilities |
| --- | --- |
| Owner | Manage organization lifecycle, ownership, roles, integrations and policy. Review only where separation of duties permits. |
| Administrator | Manage membership, integrations, project access, policy, and sensitive settings within delegated scope. |
| Developer | Create and configure permitted projects, edit authorized settings, start/cancel/retry permitted runs, and submit changes and approval requests. Protected environment secret management requires an explicit capability. |
| Reviewer | Review runs, findings, proposals and scoped approval requests. Production and security reviews require the relevant approval capability. |
| Viewer | Read authorized projects and safe reports according to artifact classification. |

Use Argon2id for passwords, opaque rotating sessions with Secure/HttpOnly cookies and suitable SameSite settings, CSRF tokens and Origin checks on state changes, expiring scoped CLI tokens, explicit CORS allowlists, OIDC state/nonce/PKCE, and session revocation on role removal. Rate-limit login and recovery by network and identity, rate-limit abusive webhook, run, and model requests by scope, and enforce tenant checks in API, database, event streams, tasks, and artifact access. Do not let a user select an organization solely through a request header.

## Secrets service

1. Accept value writes over TLS on secret-specific routes. The Nginx edge can route these to the broker with broker-side authentication or a separately scoped authenticated request identity. Suppress request body capture, UI persistence, debug traces, and generic proxy buffering for those routes. Clear pasted/uploaded input after successful write. Store only sanitized metadata and version refs in onboarding or project forms.
2. Parse dotenv input in a bounded stream with strict decoding, key and size limits, deliberate quoting and multiline rules, and per-line error codes that omit values. Treat values as literals. Flag duplicate names within a submission and existing-name collisions without replacing any values until the authorized user explicitly selects replacements. Perform a confirmed bulk write atomically and do not retain the upload.
3. Encrypt value versions with AEAD envelope encryption and bind organization, project, environment, variable name/id, and version as associated data. Use a KMS-backed wrapping key in production and an operator-provisioned local key for development. Restrict unwrap to the broker identity. Version credentials on rotation, prevent use of revoked versions, and test boot/restore with the right keys.
4. Ordinary reads return name, classification, scope, availability, required/configured state, version, and permitted timestamps only. A separate service-only lease redemption path requires an attested workload identity, environment, stage or rollout attempt, purpose, exact referenced version, current policy and expiry. Issue narrowly scoped one-time grants and audit issuance, redemption, failure, rotation and revocation without value capture.
5. Sensitive build-time variables use short-lived BuildKit mounts in protected build steps. Use synthetic or test-only inputs for untrusted refs. BuildKit mounts limit how values are supplied. A Dockerfile or build script consuming a value can still copy it, so production secrets require a separately trusted workflow, scoped credentials, controlled network, and artifact checks. Restrict raw logs and output on secret-bearing jobs. Never emit dotenv files, secrets in Docker build arguments/image environments, or recovered credentials in artifacts. [Docker build secrets](https://docs.docker.com/build/building/secrets)
6. Use environment-specific runtime injection through the authorized target controller, such as orchestrator-managed mounts or process environment when needed for compatibility. Use ephemeral files with restrictive permissions if an adapter requires them and delete them on job cleanup or reaping. Developer, preview, testing, staging, and production environments have independent credential grants. Changing a variable creates a version and a separate redeploy action.
7. Warn on potentially public prefixes including `VITE_` and `NEXT_PUBLIC_`. Block assigning sensitive values to a client-exposed channel. Require acknowledgement for intentional publication of a non-sensitive value. The agent view receives names, configuration status and sanitized metadata. It cannot redeem leases.

Bound and sanitize logs before persistence, streaming, indexing, export, or provider requests. Redact known leased values and recognized encoded variants where feasible, disable shell tracing for secret-bearing steps, and block/quarantine suspect uploads and scanner evidence. A model or log filter cannot guarantee detection of arbitrarily transformed output from a hostile program. Reduce that risk through trust separation, narrow token lifetime and scope, restricted egress, and keeping protected secrets away from untrusted code.

## Execution and integration controls

- Run untrusted code using ephemeral isolated workers on a dedicated execution host or isolated node pool. Use unique workload identity, non-root processes, no privilege escalation or host namespace sharing, scoped temporary storage, CPU/memory/PID/disk limits and enforced timeouts. Block metadata and host network access. On cancellation or lease expiry, tear down processes, mounts, and outstanding artifact permissions.
- Separate checkout and execution. Allow only vetted provider hosts and repository IDs, disable hooks and uncontrolled recursive resources, constrain checkout and artifact paths, defend against symlink traversal, and verify source SHA. Start worker egress blocked and open only stage-specific package, source, report or registry paths through the controlled network. Control-plane, secret and deployment services have distinct identities.
- Verify GitHub webhook raw body HMAC, check installation, and deduplicate provider delivery IDs. Require GitLab signing when supported. For supported installations with only legacy token verification, use scoped high-entropy tokens, TLS, constant-time comparison, connection binding and replay protection. Validate required provider capabilities during setup. [GitHub webhook validation](https://docs.github.com/en/webhooks/using-webhooks/validating-webhook-deliveries) · [GitLab webhooks](https://docs.gitlab.com/user/project/integrations/webhooks/)
- Return artifact metadata through scoped queries. Use short-lived download grants or authenticated streaming for sensitive evidence. Preserve original scanner output under restricted encrypted storage after secret safety checks. Quarantine secret-bearing reports behind a separate restricted retention path. Display normalized redacted evidence and source refs.
- Conduct defensive checks on owned or authorized source snapshots, dependencies, OCI artifacts, infrastructure definitions, and ordinary test traffic from a platform-owned preview. Use passive ZAP observations within the preview. The release policy treats missing required security evidence as blocked. [ZAP passive scanning](https://www.zaproxy.org/docs/desktop/start/features/pscan/)
- Restrict deploy adapters to enrolled targets, typed actions, verified image digests, and authorized roles. For production, use namespace- or target-scoped privileges and short-lived identities. Confirm rollback approval and verify health before recording success.

## Approval enforcement

Evaluate organization baseline and project restrictions at preflight, stage scheduling, secret access, application of proposals, deployment, reversal, and suppressions. Organization requirements set a floor. Check required stages, known scan completeness, severity thresholds, unresolved findings, required test and coverage evidence, branch protection, target trust, retry limits and action authority. Persist the decision and evidence.

Bind approvals to action, subject, project/environment, reviewed revision, proposal or artifact digest, target/configuration where relevant, rule version, reviewers, and expiry. Requesters cannot self-approve sensitive actions. Changes to the reviewed inputs invalidate approvals. Re-evaluate current rules and reviewer eligibility just before applying and fail closed when permissions or evidence are stale. Record effect intent and reconcile with the provider before repeating an uncertain external operation.

Back up the database, object store and key configuration. Restore into a scoped environment and verify access, decryption and expiration before promotion. Record security-relevant changes and access outcomes in auditable storage with restricted write/delete permissions and retention.

## Phase 1 controls in use

The development edge uses TLS and per-network authentication throttling. Redis applies a second limiter keyed by normalized account identity. Passwords use Argon2id. Opaque session verifiers are stored as hashes and browsers receive a Secure HttpOnly cookie. Cookie-authenticated writes require the configured HTTPS Origin and a session-bound CSRF token. FastAPI uses the restricted PostgreSQL runtime role through transaction-local identity context. Browser-facing workspace records are protected by RLS and explicit route authorization.

Invitations are generated as authenticated, single-use links for manual delivery. The stored value is a hash. Acceptance requires the intended account address. Removing or demoting an administrator revokes unused invitations they issued. Phase 1 uses local password identity. OIDC, service identities for workers, and application secret brokerage remain scheduled for later implementation.

## Phase 2 secrets and source isolation

Every stored value, including non-sensitive configuration, uses an independently generated AES-256-GCM data key. A separate AES-GCM wrapping operation protects the data key. Associated data binds purpose, organization, subject, project/environment where applicable, and value identity. An update that changes only required or availability metadata can reference the same sealed value. Revoking a value revokes all versions that reference it. Public reads return version and classification metadata. Scoped broker requests and credential submissions are omitted from request body logging, public errors, and audit records.

The development script generates a distinct wrapping key and internal identities in the ignored, owner-readable local environment file. Only the vault container receives the wrapping key. Preserve it with development data backups. A production vault should delegate wrapping and unwrapping to the key management service under its workload identity, version the key identifier, audit the cryptographic operation independently, and rotate by rewrapping data keys. Use mTLS or equivalent authenticated transport on private service paths. The Compose environment uses isolated private networks and short, scoped service interfaces.

Provider archives are untrusted input. The read-only source service bounds their compressed size, expanded size, file count, and inspected text. It does not extract archives to disk or read actual dotenv files. Known template paths yield variable names with file and line evidence. A public client prefix requires explicit acknowledgement, and sensitive values are rejected in public channels. Future worker injection uses the [lease contract](packages/contracts/secret-lease.schema.json).

## Phase 3 runner enforcement

The fixture profile runs only synthetic Git commits generated from the bundled examples and checks source SHA, archive SHA-256, approved command strings, service roots, and the optional testing marker. It uses ordinary Docker and is limited to these operator-owned fixtures. Arbitrary repositories require a dedicated execution host with gVisor registered as `runsc`. Selection is fail-closed. Both profiles request a non-root UID, dropped Linux capabilities, no-new-privileges, read-only root, bounded tmpfs, CPU, RAM, PID and descriptor limits, a deadline, and network mode `none`. No host paths or Docker socket are mounted into sandbox jobs. Worker daemon access stays on the enrolled runner host.

Secrets stay encrypted in Phase 2 storage. A pinned stage can redeem its explicit build or runtime references using the broker. Redemption checks the worker, attempt, current project/repository authorization, expiry, environment, value version, and revocation. Heartbeats fence use of an expiring or revoked lease and stop the sandbox on loss of authorization. Values are passed in input to the sandbox shell and omitted from Docker arguments, browser payloads, audit logs, and execution events. The broker suppresses repository-controlled logs and artifacts from stages that receive values because exact-string redaction cannot stop arbitrary transformations. Arbitrary-variable workers withhold test reports as well. Trusted fixture tests return constrained counts for the synthetic marker. Reported exit status and timing remain narrow observable channels.

An independent host watchdog removes a sandbox when its worker exits or stops forwarding authorized heartbeats. Docker also removes the sandbox when its bounded process lifetime ends. Source and artifact handling rejects escaping archive paths and strips symlinks, devices, and known credential files. Retained downloads are tenant-authorized and sent as attachments with a checksum. The Phase 3 artifact adapter cannot establish that arbitrary committed content contains no credentials. Sensitive build-time values require an isolated BuildKit mount and are blocked until that adapter is available.

## Phase 4 scanner trust controls

Scanner commands and rules are chosen by the trusted worker. Project-controlled ignore configuration is excluded from scanner snapshots, and supported scanners disable inline ignore pragmas. Scanner sandboxes receive a source snapshot or an operator-admitted archive. They receive no application variables and use no outbound network. Only public advisory caches are made available to dependency scans.

The broker records ruleset and scanner image provenance, exposure-safe references, and the raw report checksum. Raw match strings, request and response bodies, tokens, and source excerpts do not enter the project data or execution events. Incomplete or unavailable reports cannot satisfy mandatory policy. Workspace minimums are merged into the run policy, and current scanner policy is checked at claim and before creating a packaging inventory. Open and in-review critical findings block production packaging.

## Phase 5 model and evidence boundary

The AI transport accepts normalized platform data under a bounded schema. Untrusted log text becomes categorized evidence attached to genuine sequence numbers. Scanner evidence comes from the sanitized Phase 4 projection. Repository evidence is restricted to the verified synthetic snapshot adapter. Vault credentials, variable value envelopes, unsanitized scanner output, artifact bodies and generic network or shell interfaces are outside the tool registry.

Prompt input contains separate trusted instructions and bounded untrusted JSON. Tool selection and argument checks execute in the backend. The model cannot enlarge an allowlist or change scope by embedding instructions in documentation, log data or outputs. Endpoint selection comes from workspace policy and the operator origin list. The gateway disables redirects, separates model access credentials from inference data, and enforces timeout and response-size caps.

Investigations store public summaries, typed evidence pointers and human review decisions. Backend access is checked before queue processing, tool calls, final validation and each event replay batch. Core security and production policies continue to operate independently.

## Phase 6 review and mutation

Review decisions use current workspace authorization and bind the approval to the SHA-256 diff checksum, base SHA, source, action, project, run, pipeline, configuration and approval policy revision. Private validation currently admits synthetic fixtures with secretless execution. The isolated writer verifies the existing base and creates only a deterministic `remediation/` ref. Its Git commands do not execute repository code or update protected branches. The production packaging gate retains its existing requirements. Finding reviews are scoped audit dispositions with expiration and explicit reopening. [Phase 6 report](docs/phase6-remediation.md)
