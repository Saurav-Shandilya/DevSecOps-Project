# Pipeline Lifecycle

In **DevSecOps Project**, CI/CD pipelines evolve from a deterministic repository inspection into versioned canonical graphs, linted provider workflows, tracked executions, and release provenance.

## 6 Lifecycle Stages

1. **Detection (`repositories/detection.py`):** Streams repository tarball in memory (`detector 2.0.0`), extracting languages, frameworks, runtime versions, Dockerfiles, and environment variable references.
2. **Recommendation & Generation (`pipelines/api.py`, `graph.py`):** Synthesizes an immutable canonical DAG (`pipeline_definitions` -> `pipeline_versions` -> `pipeline_stages` + `pipeline_stage_dependencies`) mapped across up to eight logical delivery phases.
3. **Interactive Visual Editing & Policy Validation (`builder.tsx`, `validate_graph`):** Users add/remove optional scanners, tune timeouts/retries, wire masked environment variables, and verify policies.
4. **Native Workflow Export & Synchronization (`github_workflow.py`, `export.py`):** Compiles the DAG to `.github/workflows/devsecops.yml` (verified via `actionlint 1.7.12`) or `.gitlab-ci.yml` and commits to the target branch via Pull Request or Direct Push (`[skip ci]`).
5. **Execution & Reconciliation (`github_reconcile.py`, `worker_api.py`):** Tracks live stage status, console logs, test summaries, scanner provenance reports, and unexpired build/SBOM artifacts.
6. **Comparison, Triage & Verification (`executions/compare`):** Supports run-to-run diffs, AI Stage-Fix diagnosis, remediation branches, and release readiness verification.

