# Canonical Pipeline Graph Model (DAG)

Every saved pipeline version is persisted as an immutable Directed Acyclic Graph inside PostgreSQL (`pipeline_versions`, `pipeline_stages`, `pipeline_stage_dependencies`).

## Schema & Validation Constraints (`pipelines/graph.py`)

1. **Acyclic Check (`topological()`):** Cycles across `depends_on` edges are rejected statically with HTTP `422`.
2. **Stage Uniqueness & Slug Bounds:** Stage keys must be unique per `pipeline_version`; names and timeouts (`10..3600s`), retries (`0..3`), and failure behaviors (`fail_fast`, `allow_failure`, `policy_gate`) follow strict Pydantic validation.
3. **Mandatory Initialization Root:** Every graph must retain exactly one Phase 1 initialization stage (`Resolve pinned source`). Deleting it returns a validation error so no orphan execution starts without source provenance.
4. **Canonical Digest (`canonical_digest()`):** Computes a normalized JSON SHA-256 fingerprint of the graph so execution ledgers and approvals can detect even minor topology modifications.

## Multi-Exporter Targets

Because the canonical DAG stores neutral stage kinds (`init`, `build`, `test`, `scanner`, `package`, `deploy`) rather than YAML strings, `export.py` and `github_workflow.py` compile cleanly to:
- **GitHub Actions (`github-actions`)** — Primary rich 8-phase multi-job YAML with `needs:` edges and pinned containers.
- **GitLab CI (`gitlab-ci`)** — Multi-stage `.gitlab-ci.yml` representation using `needs:` DAG syntax.
- **Local Execution Engine (`worker_api.py`)** — Steps claimed sequentially/topologically by isolated `executor` workers.

