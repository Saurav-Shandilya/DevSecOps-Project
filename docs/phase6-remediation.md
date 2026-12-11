# Phase 6 remediation implementation and qualification

Phase 6 has implementation approval. The Phase 7 gate remains closed pending explicit review. This report records observed outcomes from private synthetic repositories and lists the qualifications still outstanding.

## Architecture

```mermaid
flowchart LR
    A[Recorded failure or finding] --> I[Phase 5 investigation and evidence]
    I --> M[Ollama remediation proposal]
    M --> V[Deterministic Git validation]
    V --> H[Human review and immutable approval binding]
    H --> G[Private Git writer]
    G --> R[Commit-pinned validation pipeline]
    R --> D[Independent run and scan comparison]
    D --> W[Remediation workspace]
    D -->|Verified| E[Scoped verified outcome memory]
    D -->|Unresolved or incomplete| P[Further review]
```

The public API reserves generation and stores its lifecycle in PostgreSQL. The existing model gateway passes bounded synthetic evidence to local Ollama. The proposed edit locates an existing line in a pinned file. The control plane constructs a unified diff, and the separate private writer applies it to a temporary Git index. Only independently enrolled fixture trees can progress. Reviewers approve an exact scope, checksum, base, action, configuration, pipeline and policy revision. The writer verifies the base and creates a new namespaced ref atomically. The broker serves the resulting signed-off archive to the fixture worker, which checks the independently enrolled SHA and archive digest. The verifier reads completed results after the execution transaction commits. [Git ref transactions](https://git-scm.com/docs/git-update-ref)

The local writer uses a dedicated private service token and a separate broker archive identity. No Git provider credential is provisioned for Phase 6. GitHub and GitLab adapters use their respective commit and draft review APIs and deterministic branch names in contract tests. Their live activation requires scoped private integrations and a review of provider reconciliation and branch protection. [GitHub Git references](https://docs.github.com/en/rest/git/refs) · [GitLab commits API](https://docs.gitlab.com/api/commits/) · [GitLab merge requests API](https://docs.gitlab.com/api/merge_requests/)

## Implemented features and changed files

| Surface | Implementation |
| --- | --- |
| Proposal and policy | Versioned model, patch and capability contracts, scoped evidence, deterministic local validation, approval and decision enforcement, revision requests, generation cancellation and bounded apply retries. [API](../services/api/devsecops/remediation/api.py) · [Contracts](../services/api/devsecops/remediation/contracts.py) · [Proposal service](../services/api/devsecops/remediation/proposals.py) · [Governance](../services/api/devsecops/remediation/governance.py) |
| Repository and runner | Private bare repositories with scoped refs, unchanged enrolled base, Git tree and digest checks, broker-only archive access, pinned validation pipeline and anonymous scanner-cache cleanup. [Writer](../services/api/devsecops/remediation/writer.py) · [Provider adapters](../services/api/devsecops/remediation/providers.py) · [Pipeline service](../services/api/devsecops/pipelines/service.py) · [Broker](../services/api/devsecops/pipelines/worker_api.py) · [Runner](../services/worker/runner.py) · [Watchdog](../services/worker/watchdog.py) · [Compose](../compose.yaml) |
| Evidence and review | Scoped before-and-after evidence, finding review and exception expirations, reviewer assignments, immutable audit events, MCP status and verified-memory ingestion. [Verifier](../services/api/devsecops/remediation/verification.py) · [Models](../services/api/devsecops/remediation/models.py) · [Migration](../migrations/versions/20261210_09_remediation.py) · [MCP tools](../services/api/devsecops/agents/evidence.py) |
| Workspace | Stored metrics and activity, evidence links, read-only Monaco diff, patch download/copy, Approval Center, review actions and comparison. Pipeline investigations and Security Center link to remediation. [Workspace](../apps/web/src/remediation/workspace.tsx) · [Integration panels](../apps/web/src/remediation/panels.tsx) · [Styles](../apps/web/src/remediation/styles.css) · [Monaco editor](../apps/web/src/pipelines/editor.tsx) |
| Qualification | Synthetic fixture admission, private API demonstration, real PostgreSQL authorization tests, provider transport contract tests and a Playwright journey. [Fixture catalog](../examples/phase3/build_catalog.py) · [Live demonstration](../examples/phase6/verify_remediation.py) · [Controlled failure](../examples/phase6/verify_failed.py) · [Backend tests](../services/api/tests/test_phase6.py) · [Browser test](../apps/web/tests/remediation.spec.ts) |

## Genuine build remediation

Ollama `qwen2.5:1.5b` generated the patch from the exact repository contents and recorded build failure. The inference reported 713 input tokens and 43 output tokens. A separate workspace administrator approved it. Repeated application returned the original attempt and validation run. The writer created an isolated branch from `10ee04f9ca17a77668bbcb9c713b723b555fc0f1` to `13b212c3a0c220fd3b4835226dcbed4fc957f2a1`. [Build evidence](evidence/phase6/build.json)

```diff
--- a/settings.json
+++ b/settings.json
@@ -1,3 +1,3 @@
 {
-  "entries": 2
+  "entries": 3
 }
```

| Recorded check | Before | After |
| --- | --- | --- |
| Execution | `1f9b5896-3280-41e5-b88f-c04b58c68a5f` | `8e5eb188-a654-4349-8652-2f393accdd3b` |
| Build stage | Failed with exit code 1 | Succeeded |
| Test result | 1 passed, 0 failed | 1 passed, 0 failed |
| Scanner report records | 5 | 5 |
| Pipeline outcome | Failed | Succeeded |
| Original issue | Recorded build failure | Verified, with no new findings |

Approval `d3fe4880-03c7-41c4-98e7-c4afd08e23ca` was bound to diff SHA-256 `40d209324185dd7b4197f3be3cea8d81af8095ae6b4834e674c4a5a7eebcca52`. A self-approval request received HTTP 403, a cross-tenant request received HTTP 404 and the MCP write request was denied. The fixture writer reported the remote request as blocked.

## Pending requirements and production qualifications

- General pinned source retrieval and edit validation outside the enrolled fixtures, including dependency upgrades outside the enrolled npm package and reviewed advisory set, arbitrary source findings, pipeline YAML, deployment and runtime configuration, and secret exposure treatment. Raw source transfer through hosted models remains unqualified. Credential rotation needs an explicitly authorized integration.
- Live private GitHub and GitLab repository access, separately scoped writer credentials, enrolled protected branch policies, provider-delivered webhooks, and managed GitHub Actions and GitLab CI execution.
- Production runner qualification and isolated BuildKit, Maven and Gradle execution, production artifact storage, production TLS, and OIDC authentication.
- Gates 4D–4H still require individually defined acceptance criteria. Their existing evidence and status are preserved in [TESTING.md](../TESTING.md).
- The fixture validator admits known source trees and a synthetic, secretless profile. A scan with missing comparable coverage cannot resolve a finding. The application records finding dispositions while the production packaging gate retains its existing policy.
- Generation is queued after the HTTP response in the API process. Interrupted generation can be retried within the recorded attempt ceiling. A separately leased durable generator, aggregate remediation cost quotas, and automated revision after failed validation remain pending. Operator and model write tool exposure remains limited to scoped statuses and controlled application actions.

## Test, Dockerfile and rejection demonstrations

| Scenario | Recorded result |
| --- | --- |
| Application test | Ollama selected the arithmetic operator in `calculator.js`. The diff changes `return subtotal - fee` to `return subtotal + fee`. The original run recorded one failing and one passing assertion. The approved commit `d7a62edffae21d98467bc668540edca6053c59b7` passed both unchanged assertions. [Test evidence](evidence/phase6/test.json) |
| Dockerfile security finding | Hadolint reported `DL3000` for `WORKDIR app`. Ollama proposed `WORKDIR /app`. Comparable Hadolint output at `38d45f2a40d90abdb0149130daf7bca02351bd3e` omitted the original finding, the run passed and the verifier recorded a verified resolution. The image scan stages recorded unavailable coverage because the fixture had no admitted image. [Dockerfile evidence](evidence/phase6/dockerfile.json) |
| Rejected proposal | An independent administrator rejected a real generated build patch. The apply request returned HTTP 409 and the isolated ref was absent. [Review evidence](evidence/phase6/rejected.json) · [Git refs](evidence/phase6/git-refs.json) |
| Expired or changed approval | Deterministic writer contract tests changed the diff, base, digest and expiry independently. Each request was denied before opening Git. An explicit branch override was rejected by the request contract. PostgreSQL rejected mutation of an approval digest through the application role. |
| Failed patch and revision | A deterministic draft changed `entries` from two to four on the synthetic fixture. A separate administrator approved it, and the real Git commit `0b7577ee2941affd931ca14802b7aa64618ea86e` was executed. The build failed again and verification remained unresolved. A different patch entered review with a new checksum and approval. An attempted application before fresh approval returned HTTP 409. [Controlled failure and revision](evidence/phase6/controlled-failure.json) |
| Unauthorized action | Live HTTPS requests confirmed that self-approval, cross-tenant approval and an MCP write call were denied. Local Git inspection confirmed that the main refs still point to the original commits. [Build evidence](evidence/phase6/build.json) · [Git refs](evidence/phase6/git-refs.json) |

The build, test, and Dockerfile cases record optional incomplete scanner reports where applicable. Their qualified checks used the unchanged fixture graph, preserved existing mandatory policy and never treated a missing scanner report as an observed improvement.

## Dependency remediation

The original Trivy scan reported `CVE-2026-4800` for lodash `4.17.20`. The catalog records the reviewed registry version, tarball and integrity, alongside applicable published advisories. Ollama selected `4.18.1` within the existing major-version range. The writer validated the resulting exact lockfile diff. [npm registry](https://registry.npmjs.org/lodash/4.18.1) · [CVE-2026-4800 advisory](https://github.com/advisories/GHSA-r5fr-rjxr-66jc) · [CVE-2026-2950 advisory](https://github.com/advisories/GHSA-f23m-r3pf-42rh)

The approved commit `cdeb84c0d4a0ed3a83cb79c677d4693aea43f0fd` passed the build and lockfile tests. Syft observed `4.18.1` in the new SBOM, and Trivy and Grype completed with comparable coverage. The recorded high-severity finding count went from three to zero. These tests exercise lockfile and inventory compatibility in the offline fixture. Runtime validation against an installed application dependency remains pending. [Dependency evidence](evidence/phase6/dependency.json)

## Browser captures

- [Remediation dashboard](screenshots/phase6/dashboard.png)
- [Monaco diff](screenshots/phase6/monaco-diff.png)
- [Approval Center](screenshots/phase6/approval-center.png)
- [Before-and-after comparison](screenshots/phase6/comparison.png)
- [Dark mobile proposal](screenshots/phase6/proposal-dark-mobile.png)

## Database migration and operation

PostgreSQL applied revision `20261210_09`. All eight new tables have forced row-level security. The installed vector extension remained at `0.8.2`, the recorded Phase 4 execution remained in the same database and scoped verified-outcome rows were present. A scoped memory query returned the verified dependency fix. [Migration facts](evidence/phase6/migration.json) · [Verified memory retrieval](evidence/phase6/verified-memory.json)

The writer's private Git volume contains the genuine approved branches. The commit parents equal the pinned base commits. The original main branches retained their earlier SHA values. [Git refs](evidence/phase6/git-refs.json)

## Commands and observed checks

| Command | Result |
| --- | --- |
| `docker compose run --rm --no-deps migrate` with the current source and migration mounts | Existing PostgreSQL upgraded to `20261210_09`. |
| `docker compose run --rm --no-deps migrate alembic check` | Passed. No new upgrade operations. The existing vector reflection warning remains. |
| `ruff check --no-cache services/api migrations` and `pytest -q` in the PostgreSQL-backed test container | Passed. 44 backend tests, including separate deterministic provider protocol tests and real PostgreSQL authorization. The existing Starlette TestClient deprecation warning remains. |
| `npm run lint`, `npm test`, and `npm run build` from `apps/web` | Passed. Four component tests, TypeScript, and Vite production output. Vite reported the existing Monaco chunk-size and mixed Security Center import warnings. |
| `docker compose build api remediation-writer` | Both images built. |
| `./infra/scripts/run-fixture-worker.sh --url https://localhost:8443 --parallel 2` | Registered the private worker with the enrolled fixture profile. The worker now removes anonymous scan caches on normal and watchdog cleanup paths. |
| `python3 examples/phase6/verify_remediation.py --destination /tmp/devsecops-phase6-evidence` in subsets | Recorded genuine Ollama build, test, dependency, Dockerfile and rejected-proposal evidence. |
| `PLAYWRIGHT_BROWSERS_PATH=/tmp/devsecops-playwright-165 DEVSECOPS_LIVE_REMEDIATION=1 npm run test:e2e -- tests/remediation.spec.ts` | The live journey completed against the real Git writer and runner on the first successful pass, including mobile dark and comparison. Dashboard metric rendering was then checked separately after fixing the query. |
| `docker compose exec -T api python - < examples/phase6/verify_failed.py` | Passed the deterministic-draft negative control. Actual approval, a local Git commit, pipeline failure and fresh-approval enforcement were recorded. |
| Prior Playwright journeys | Seven existing journeys passed across accounts, invitations, pipelines, GitHub read onboarding, GitLab read onboarding and the Security Center. The serial Security Center retry passed after scanner cache cleanup. The prior AI browser journey timed out waiting for a Build agent result, including on the diagnostic retry with both local models resident. |

Detached anonymous Trivy caches exhausted the filesystem during verification. The work removed explicitly identified caches from this run and added volume removal to fixture sandbox cleanup and the watchdog. Named storage and existing database records were preserved.

Review the [Phase 6 acceptance checklist](../TESTING.md#phase-6-acceptance-report) before considering Phase 7. Live provider writes, general source qualification, automatic revision orchestration and the prior AI browser regression remain open.
