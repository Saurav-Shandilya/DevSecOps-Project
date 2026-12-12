# Pipeline engine

The eight execution phases define a run. [PLAN.md](PLAN.md) defines the delivery phases.

| Execution phase | Implementation contract |
| --- | --- |
| 1. Initialization | Resolve the authorized ref to its exact commit, clone in a dedicated worker, verify the SHA, inspect bounded manifests and produce a typed plan and environment descriptor. |
| 2. Build | Derive reproducible install/build adapters for npm, Python/pip, Maven/Gradle, and Go. Choose lockfile-aware commands where present, support project overrides in a sandbox and use an isolated Buildx builder for OCI images. Record logs, dependency/lockfile evidence and immutable artifacts. |
| 3. Testing | Run applicable unit, integration and functional suites with Jest, Vitest, Pytest, JUnit and Go Test adapters. Preserve supported reports and normalized counts/coverage. An absent required report or unknown coverage blocks a gate that depends on it. |
| 4. Source and dependency security | Run applicable Semgrep, Bandit, Gosec, Gitleaks and Trivy filesystem checks on the authorized snapshot. Snyk is an optional credentialed SCA adapter. Capture config and package findings; version parser, tool and advisory data. |
| 5. Container security | Run Hadolint when a Dockerfile is present. Use Trivy and Grype for eligible immutable images and record OS, dependency and configuration evidence per adapter. |
| 6. Dynamic checks | Start an eligible service in an isolated preview. Wait for a bounded readiness endpoint. Observe normal functional traffic with passive OWASP ZAP, enforce the preview identity and network boundary, and record report provenance and findings. An unsupported project or unavailable report has an explicit status. [ZAP passive scanning](https://www.zaproxy.org/docs/desktop/start/features/pscan/) |
| 7. Packaging and release | Generate SBOM with Syft, produce digest-bound metadata and provenance, package approved artifacts, and use Buildx to publish OCI manifests to an authorized registry such as AWS ECR or GHCR. Record tags and resolved digests, enforcing publication policy and approval where required. |
| 8. Deployment | Use the environment's enrolled adapter, approvals, digest and configuration snapshot for rollout. Persist health and release verification. Track rollback ancestry and readiness in deployment history. |

## Canonical DAG

Each immutable version contains a graph schema version, typed stage IDs, dependency edges, allowlisted adapters, versioned preset, safe conditions, resource policy, timeout, retry limits, classified variable references, reports, thresholds and approval gates. UI coordinates are optional metadata. Validate unique nodes, existing dependencies, cycle freedom, declared output/input pairs, capable runners, phase invariants and organization-mandated gates. Conditions are typed predicates over recorded metadata and predecessor states. Define skipped-stage propagation explicitly. Mandatory controls cannot be bypassed by conditional or alternate paths.

Build/test and read-only source checks may run in parallel after initialization. Dockerfile review can start before image build. Container checks depend on a built artifact, and dynamic checks depend on readiness. Packaging may prepare metadata early; publication and deployment wait for policy-required results and approvals. An eligible branch and trusted artifact are prerequisites to protected deployment.

The same canonical version drives execution and the GitHub Actions and GitLab CI renderers. Export supported jobs, dependency relationships, timeouts, variables by reference, and supported conditions. Scope GitHub Actions permissions and pin actions. For GitLab dedicate isolated runner pools with explicit tags and protected eligibility. Validate output with provider-appropriate linting and fail on incompatible semantics. Monaco can validate edited YAML and import the supported subset into a canonical version after review. Running CI scripts exported to a provider is opt-in, and managed release actions require trusted platform identity and backend checks.

## Execution state and recovery

Run states are `queued`, `running`, `waiting_for_approval`, `canceling`, `succeeded`, `failed`, `canceled`, and `blocked`. Stage states additionally distinguish pending work, justified skip, execution error, and timeout. The state machine handles a stage with findings separately from a tool crash, then the policy engine selects the required outcome.

Persist a new attempt for each allowed retry. Fence claims with attempt identity and lease generation, and surface the retry reason. Retry transient execution errors automatically within policy. Re-evaluate affected nodes and invalidate downstream evidence when an eligible upstream attempt is replaced. Reruns create a new run and explicitly pin the selected source and configuration. Cancellation revokes pending work, stops affected sandboxes and reconciles external effects already started.

Logs are captured from actual subprocess output in sequenced chunks. Run events record stage/attempt changes, approval waits, log cursors and artifacts. API, CLI and dashboard all reconnect to durable progress. An unavailable check, stale attestation or missing report cannot pass a mandatory gate.

## Phase 3 execution contract

The pipeline editor publishes the approved build settings and canonical DAG as an immutable version. Each stage records its adapter, service root, tools, commands, resource bounds, timeout, retry policy, dependencies, and authorized variable names. Additional detected roots require user approval. A verified cycle-free graph must retain logical phases 1–8 and the generated mandatory edges. Workspace managers own the execution policy. Source, container, and dynamic security and deployment display an explicit unavailable reason. Local packaging collects an artifact inventory. Registry publishing, SBOM generation, and rollout remain scheduled capabilities.

Go versions such as `1.24.0` map to the approved minor-series image, such as `golang:1.24-bookworm`. This applies to detected and saved build settings and both provider exports. If a runtime is unavailable, users with write access can edit the primary build settings or correct the affected additional service from the builder, then validate and save the graph.

```mermaid
flowchart LR
    A[Resolve exact commit] --> B[Build approved services]
    A --> C[Test approved services]
    B --> D[Inventory local artifacts]
    C --> D
    A -. unavailable .-> S[Source, container and dynamic security]
    D -. unavailable .-> E[Deployment]
```

PostgreSQL stores queued stages and serializes state transitions on the run row. Redis signals workers that new work may be ready. Polling and lease recovery continue from PostgreSQL after Redis loss. Worker attempts have fenced leases. Failed and timed-out attempts retain their results, and automatic retries honor the pinned graph and current execution policy. Cancelled jobs lose their worker authorization at the next heartbeat. A retry creates a new attempt on the existing execution. A rerun creates a new execution using the pinned snapshot.

The host runner acquires an exact source archive through the worker broker, bounds and normalizes it, and populates a disposable, network-disabled sandbox. The fixture runtime only accepts the bundled catalog. Other repositories require the named gVisor runtime, and their dependency cache must be supplied by the operator in approved images. Provider workflows target isolated self-hosted runners and are exported for review. Provider policies, protected variables, environment scope, host isolation, and artifact handling require configuration on the provider.

Test summaries currently support Node TAP, Python unittest, JUnit-compatible XML, and Go JSON. A command can succeed without emitting a supported report. The UI distinguishes that from a parsed successful suite. Build outputs collect only the configured output directory. Secret-bearing stages restrict output collection. BuildKit, remote image publication, coverage collection for arbitrary runners, and provider execution telemetry have separate acceptance requirements.

## Provider execution qualification

For GitHub, use a private test repository with the generated workflow committed to its default branch by an authorized maintainer. Configure an isolated Linux self-hosted runner and only the referenced Actions secret names. Dispatch qualification needs a GitHub App installed on the test repository with Actions write and Contents read. Logs and artifact retrieval need Actions read. Verify the exact repository commit, workflow, and runner before accepting a provider result. [GitHub manual workflow requirements](https://docs.github.com/en/actions/managing-workflow-runs/manually-running-a-workflow)

For GitLab, commit the generated `.gitlab-ci.yml` to a private test project. Register a project-scoped runner tagged `devsecops-isolated` with an isolated Docker executor. Use dedicated protected or masked CI/CD variables. Dispatch and log retrieval need a scoped project token with API access and the appropriate project role. [GitLab CI Lint endpoint](https://docs.gitlab.com/api/lint/)

The platform exports provider YAML. Managed dispatch, run reconciliation, result ingestion, and automatic webhook fanout remain pending. Provider jobs rely on the provider's approval, networking, and isolation configuration. Export refuses platform-only mandatory security and human-approval policies.

## Phase 4 scanner stages

Detection adds source scans after checkout, before packaging, in parallel with build and test. Dockerfile evidence selects Hadolint and checks for an admitted image archive. Web detection selects passive evidence analysis. Manifest evidence selects advisory matching and SBOM generation. Optional checks may be removed while all logical phases remain represented. Workspace minimums take precedence over project rules. Mandatory missing, stale or incomplete coverage and findings at the configured severity block packaging.

The broker rechecks effective scan policy immediately before creating the local packaging inventory. For a production run, an open or in-review critical finding recorded for the project blocks production packaging even if the current run passed its configured scanners.

Provider YAML export continues to target the previously verified build-and-test subset. The platform rejects export when required security controls would be omitted by that subset. See [scanner operations](SCANNERS.md).

## Remediation validation runs

The approved local commit is recorded in a new pipeline execution with the original immutable graph and configuration version, the current authorized execution policy, and a binding to the original failure and approval. The fixture broker and worker verify the independently enrolled SHA and archive digest. Stages use ordinary leases, logs, artifacts, tests and scanner records. Generic retries or reruns of remediation validation require a new reviewed attempt. The verifier compares records at the exact commit and persists incomplete evidence explicitly. [Phase 6 report](docs/phase6-remediation.md)

## Managed GitHub execution

The managed renderer uses the saved graph to create initialization, builds, tests, selected scanner jobs and an attempt-scoped artifact inventory in `.github/workflows/devsecops.yml`. Installed workflows include manual and push triggers. GitHub-hosted workflows include a pull request trigger. A self-hosted workflow requires a dedicated Linux runner group and excludes pull-request triggers. GitHub runner capacity and billing follow the customer's plan.

Platform dispatch requires a selected workflow revision already synchronized through a reviewed PR. Manual dispatch requires the workflow file on the GitHub default branch. After a merge, refresh the pinned source and save a pipeline version before selecting its matching workflow revision. The current renderer blocks privileged stages and managed value consumption until the corresponding authorization boundary is available. Unsupported scanner stages and deferred deployment carry explicit reasons. See the [verification report](docs/github-actions-byo-report.md) for current coverage.

GitHub status and provider job/step identifiers come from the Actions API. Signed webhook events accelerate reconciliation for known runs. Polling backs off under provider errors and avoids issuing duplicate dispatches after ambiguous responses. Completed job logs and uploaded reports can arrive later than job status. The dashboard shows completed logs after retrieval through its existing SSE and log routes. [GitHub job log API](https://docs.github.com/en/rest/actions/workflow-jobs)
