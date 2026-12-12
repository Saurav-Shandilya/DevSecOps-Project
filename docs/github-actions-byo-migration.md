# GitHub Actions and bring-your-own-model migration

## Existing components

The source service already brokers GitHub App tokens, repository discovery, commit snapshots and signed webhook registration. The canonical graph, execution ledger, SSE stream, Security Center parsers, vault, approval ledger and model gateway provide the migration points. The current CI YAML exporter only renders routine builds and tests. The current AI settings store one workspace profile and the gateway uses a separate fixed Ollama embedding model.

## Migration sequence

1. Add an execution-provider boundary and immutable, project-scoped workflow revisions. Keep existing run records and local worker claims intact. Generate and lint the native workflow from the approved canonical graph. Require review of the exact workflow bytes, base commit and existing workflow file before opening a pull request on an isolated branch.
2. Dispatch through the source service with repository-scoped installation tokens. Pin the installed workflow content before dispatch. Bind the result to its GitHub run ID, attempt and commit. Project verified lifecycle data into the existing run and SSE models. Keep logs and reports unavailable until they can be collected and associated with the right attempt.
3. Extend reconciliation to automatic events and missing deliveries. Collect bounded artifacts with digest, schema and provenance checks before normalizing findings. Keep release and deployment credentials gated by backend approval at the protected execution boundary.
4. Extend the existing model gateway and settings without changing its vault redemption boundary. Preserve existing profiles as workspace defaults. Add provider catalog, per-agent routing, project-authorized fallback, usage accounting and versioned embedding profiles. Reindex into a compatible vector space before using a replacement embedding model.
5. Qualify against an authorized private GitHub repository and a private deployment target. Validate an approved model investigation and remediation branch, both runner types, and the user experience. Carry forward all outstanding acceptance requirements from earlier phases.

Existing checked-in Phase 5 and 6 code and in-progress delivery changes remain in place. This migration covers the architecture changes requested here. The repository review gate still applies to starting a new roadmap phase.
