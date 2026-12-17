# Control Plane vs. Execution Plane Separation

A foundational principle of **DevSecOps Project** is strict decoupling between **orchestration governance** (the Control Plane) and **untrusted build/scan execution** (the Execution Plane).

## Plane Comparison

| Concern | Control Plane (`api`, `vault`, `postgres`, `ai-worker`) | Execution Plane (GitHub Actions / Local `executor` Worker) |
| --- | --- | --- |
| **Trust Level** | Trusted governance perimeter holding tenant metadata & vault envelopes | **Untrusted compute** running repository build scripts, tests, and scanners |
| **Credentials Held** | Sealed Vault envelopes; never passes global DB or provider PATs to build steps | Ephemeral repository GitHub installation token / short-lived scoped secret lease (`35s`) |
| **Database Access** | Direct transactional SQLAlchemy + forced RLS | **Zero direct PostgreSQL or Redis access** |
| **Artifact Integrity** | Computes & verifies SHA-256 digests, schema formats, and scanner `subject_digest` | Produces build outputs, SARIF/JSON scanner reports, and SBOMs for upload |
| **State Ownership** | Authoritative source of runs, stages, policy verdicts, approvals, and remediations | Reports stage outcomes, logs, and artifacts back via GitHub API/webhooks or worker broker APIs |

## Execution Plane Modes

1. **Primary Mode — Native GitHub Actions (`github_api.py`, `github_reconcile.py`):**
   - Control Plane compiles `.github/workflows/devsecops.yml` from the immutable canonical DAG and validates it with `actionlint 1.7.12`.
   - Syncs workflow via PR or direct commit (`[skip ci]`), pushes encrypted environment variables via PyNaCl, dispatches `workflow_dispatch`, and reconciles GitHub run IDs, job states, streaming logs, and downloadable ZIP artifacts back into PostgreSQL (`pipeline_runs`, `github_executions`, `stage_runs`, `security_findings`).
2. **Secondary Mode — Isolated Local Fixture Runtime (`worker_api.py`, `services/worker/`):**
   - Isolated `worker` processes authenticate via `FIXTURE_WORKER_TOKEN`, obtain 45-second `execution_workers` leases and `35s` secret leases, download signed fixture tarballs from `executor`, and execute pinned scanners (`Dockerfile.scanners`) offline without network egress.

Because execution runners have zero PostgreSQL credentials and no direct access to `vault`, compromising a repository's build script or unit test cannot access other tenants, steal AI API keys, or rewrite approval records.

