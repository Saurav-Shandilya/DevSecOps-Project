# Release & Deployment Management

**DevSecOps Project** models immutable release readiness and OIDC-verified deployment tracking under `/workspaces/:id/releases`, `/workspaces/:id/deployments`, and `/workspaces/:id/environments` (`Phase 7` foundations).

![Deployment Authorization](../screenshots/github-byo/deployment-authorization.png)

## Release Readiness Gates (`releases/service.py`)

Before creating an immutable `Release` (`delivery_releases`), the backend evaluates required provenance attached to a pipeline `Run`:
- Verified **build artifacts** digest inventory (`execution_artifacts`)
- Completed **test reports** (`execution_test_results`) without failed required suites
- Current **SBOM reports** (`Syft` CycloneDX/SPDX)
- Complete **scanner coverage** (`security_scan_reports`) and passing **organization scan policy** thresholds (no unresolved blocking `critical`/`high` findings unless reviewed/approved exception exists).

If any requirement fails or coverage is missing, release provenance explicitly records the blocker list.

## Targets, Environments & OIDC Delivery

- **Delivery Targets (`delivery_targets`):** Associate environments (`staging`, `production`) with provider configurations and HTTP health probes.
- **Deployment Authorizations (`delivery_authorizations`):** Issue bounded short-lived authorization tokens checked by `pipelines/oidc.py` against signed GitHub Actions OIDC JWTs (`aud`, `repository`, `sha`, `ref`, `environment`) to prevent replay attacks (`test_github_byo.py`).
- **Rollout Health & Rollback (`delivery_deployments`, `delivery_events`):** Records passed/failed service health checks and links rollback deployments via `rollback_of`.

> **Current Scope Status:** Ledger governance, OIDC token validation, and local `delivery-broker` worker orchestration are implemented (`20261210_10`–`11`); remote production cluster drivers (Kubernetes/ECS/cloud-specific executors) are planned extensions.

