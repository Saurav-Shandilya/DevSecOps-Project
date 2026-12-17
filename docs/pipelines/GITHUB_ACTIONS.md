# Native GitHub Actions Integration

`services/api/devsecops/pipelines/github_workflow.py` compiles the project's canonical DAG directly into `.github/workflows/devsecops.yml` and statically validates the output using **`actionlint 1.7.12`**.

## Generated Workflow Anatomy

See the verified repository reference sample at [docs/generated-workflow-sample.yml](../generated-workflow-sample.yml):

1. **Triggers & Loop Prevention:**
   - Supports `push`, `pull_request`, and explicit `workflow_dispatch` (accepting optional `execution_id` / `environment` / target inputs).
   - Push triggers include `paths-ignore: ['.github/workflows/**']` so platform workflow sync commits (`[skip ci]`) never trigger duplicate runs.
2. **Permissions:** Explicit least-privilege `permissions:` headers per workflow/job (`contents: read`, plus `id-token: write` for OIDC deployment jobs).
3. **Runners (`Runner` contract):**
   - `github-hosted`: compiles to `runs-on: ubuntu-24.04`.
   - `self-hosted`: validates group identifier (`^[A-Za-z0-9_. -]+$`) and compiles to `{"group": "<group>", "labels": ["self-hosted", "linux", "x64"]}`.
4. **Scanner Containers & Provenance Scripts:**
   - Pulls pinned images (`semgrep/semgrep:1.145.0`, `ghcr.io/gitleaks/gitleaks:v8.24.3@sha256:...`, `aquasec/trivy:0.67.2@sha256:...`, `anchore/grype:v0.121.3`, `hadolint/hadolint:v2.14.0`, `anchore/syft:v1.54.1`, `ghcr.io/zaproxy/zaproxy:2.16.1`).
   - Captures exact `docker image inspect` SHA-256 `image_digest` and built OCI `subject_digest` into `$report_dir/manifest.json`.
   - Uploads outputs via pinned `actions/upload-artifact@ea165f8d65b6e75b540449e92b4886f43607fa02` (`devsecops-${{ github.run_attempt }}-<stage>`).

## Reconciliation & Job Log Backfill (`github_reconcile.py`)

When runs complete or fail on GitHub:
- Webhook events (`workflow_run`, `workflow_job`, `check_run`) or periodic reconciliation ticks map GitHub job IDs back to `stage_runs`.
- Artifacts are downloaded inside memory/size limits, verified against `manifest.json` + JSON/ZIP traversal checks, and parsed into `security_findings` and `execution_artifacts`.
- `_ingest_job_logs()` & `backfill_missing_logs()` fetch per-job logs for every executed/failed stage so the Execution UI always shows rich diagnostics without leaving blank screens.

