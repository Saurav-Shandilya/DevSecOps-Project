# Changelog

## Unreleased

- Prepared the architecture, database schema, API contracts, delivery roadmap, design system, security model, pipeline model, AI design and verification strategy for planning approval.
- Recorded light mode as the default and incorporated eight-step onboarding, write-only environment variable management and immutable configuration history.
- Implemented the Phase 1 workspace foundation with HTTPS Compose, migrations, PostgreSQL row-level security, Redis-backed rate limits, browser sessions, project records, team access controls, and persisted light/dark preferences.
- Added a responsive dashboard driven by real workspace data, scoped search, an eight-step onboarding preview, and planned-module routes.
- Added backend integration, frontend component, and Playwright coverage with a CI workflow.
- Added real public GitHub and GitLab imports, GitHub App and scoped GitLab credential enrollment, commit-pinned static detection, and signed webhook receipt with replay deduplication.
- Implemented persistent onboarding through environment configuration, an isolated secrets broker, write-only variable versioning, and immutable snapshots.
- Added project permissions, repository and build settings, configuration history, and a live-public-provider Playwright journey.

## Phase 3

- Added deterministic, versioned pipeline plans with eight logical phases and executable initialization, build, testing, and local artifact inventory.
- Added a separate execution broker, worker enrollment and stage leases, durable job state, retry history, scoped vault redemption, genuine logs and artifacts, and SSE replay.
- Added the interactive pipeline builder, native workflow export, execution detail and metrics, onboarding steps 5, 6 and 8, and reproducible synthetic Git repositories.
- Preserved the delivery gates for security scanning, remote execution qualification, and production deployment.

## Phase 4

- Added isolated defensive scanner stages, tool metadata, and real advisory and SBOM reporting.
- Added normalized project-scoped findings, cross-scanner observations, sanitized exports, and audited triage.
- Added Security Center, run report views, workspace policy controls, and fail-closed packaging gates.
- Verified all supported scanner adapters with the private fixture, including passive ZAP on recorded loopback traffic. Retained repeated finding locations and verified that unresolved critical findings and missing required coverage block packaging.

## Phase 5

- Added a durable, project-scoped investigation ledger, specialized agent task graphs, scoped evidence, provider budgets and a private model gateway.
- Added local Ollama and hosted protocol adapters, authenticated MCP evidence tools, pgvector retrieval and versioned memory.
- Added AI Agents, investigation workspaces, a contextual assistant, model settings and pipeline and Security Center investigation actions.

## Phase 6

Added the private remediation workspace, bounded Ollama patch generation, project-scoped approval ledger, isolated local Git writer, immutable pipeline validation, independent outcome verification and reviewed finding dispositions. External qualifications remain linked from the [Phase 6 report](docs/phase6-remediation.md).

## GitHub Actions and BYO model architecture migration

- Completed `20261210_15` migration covering full 8-phase / 10-scanner (`semgrep`, `bandit`, `gosec`, `gitleaks`, `trivy`, `grype`, `hadolint`, `syft`, `zap`, optional `snyk`) GitHub Actions workflow generation validated with `actionlint`, plus approved Go runtime series `1.20`–`1.26`.
- Added signed GitHub App webhooks (`/webhooks/github/app/{connection_id}`), delivery deduplication (`github_app_deliveries`), event ordering & API rate-limit backoff, missed-run reconciliation, and automatic remote execution enrollment (`github_enroll_remote_run`).
- Added SARIF 2.1.0, Snyk JSON, SPDX SBOM, Cobertura/Istanbul/Go coverage, container image metadata, and deployment verification ingestion with hardened ZIP extraction (traversal/symlink/compression-ratio checks) and delayed vs available log distinction.
- Implemented GitHub-based remediation (pinned commit file retrieval, isolated PR creation & status sync, GitHub Actions validation run, before/after verification) and backend-enforced GitHub OIDC deployment authorization (`/deployments/github/{authorize,report}`) bound to 13 fields with `jti` anti-replay.
- Added 3 local AI connection modes (`same_host`, `private_network`, `remote_tunnel`), non-mutating model discovery, live `/v1/probe-model` verification states, explicit per-agent model overrides, and per-variable GitHub secret/variable sync status & deletion.
- Carried forward external live-GitHub acceptance gates pending an authorized GitHub App installation and private demo repository. See [verification report](docs/github-actions-byo-report.md).
