# Model Context Protocol (MCP) Architecture

**DevSecOps Project** exposes an authenticated, tenant-scoped, read-only **Model Context Protocol (MCP)** Streamable HTTP server (`services/api/devsecops/agents/mcp.py` & `evidence.py`).

## Endpoint & Protocol Negotiation

- **Route:** `POST /api/v1/organizations/{organization_id}/projects/{project_id}/ai/mcp`
- **Supported MCP Revisions:** `2025-11-25`, `2025-06-18` (JSON-RPC 2.0 `initialize`, `tools/list`, `tools/call`)
- **Security Controls:**
  - Every HTTP call passes workspace RBAC + `ScopedProject` checks and optional `run_id` / `finding_id` / `deployment_id` context pinning.
  - Every SQL tool executes inside `SET LOCAL statement_timeout = '3000'` (`timeout = 3s`).
  - Result sets cap cleanly at `20` items per call (`islice(..., 20)`).
  - All returned strings pass through `redact()` to mask API tokens, private keys, AWS keys, and bearer tokens.
  - All tools carry `annotations: {"readOnlyHint": True}`. Write attempts via MCP are denied explicitly.

## Registered MCP Tools (`TOOLS` — 17 Read-Only Tools)

| Tool Name | Input Schema | Authorized Evidence Returned |
| --- | --- | --- |
| `project_metadata` | `EmptyInput` | Detected languages, manifests, build commands, runtime metadata |
| `pinned_repository_file` | `SourceInput` (`path`) | Bounded source excerpt (`480` chars GitHub / `360` chars failure fixtures) from pinned SHA, blocking hidden/credential filenames |
| `pipeline_logs` | `EmptyInput` | Redacted error & diagnostic log entries for the active `run_id` |
| `build_results` | `EmptyInput` | Stage status, exit codes, durations, failure reasons |
| `test_reports` | `EmptyInput` | Normalized `passed`, `failed`, `skipped` test counters per attempt |
| `security_findings` | `EmptyInput` | Scoped redacted findings (`rule`, `severity`, `cwe`, `cve`, `package`, `fixed`) |
| `scanner_reports` | `EmptyInput` | Scanner provenance (`image_digest`, `ruleset`, `status`, coverage state) |
| `sbom_components` | `EmptyInput` | Parsed packages and versions from CycloneDX/SPDX SBOM |
| `policy_evaluation` | `EmptyInput` | Execution policy thresholds, blocked stages, approval state |
| `release_artifacts` | `EmptyInput` | Unexpired build artifacts (`name`, `sha256`, `size_bytes`) |
| `release_readiness` | `EmptyInput` | Release gate blockers, SBOM/test/scanner report counts |
| `deployment_evidence` | `EmptyInput` | Selected deployment state, target environment, failed vs healthy service checks, rollback indicator |
| `compare_executions` | `EmptyInput` | Prior run outcomes in the same project for regression detection |
| `execution_events` | `EmptyInput` | Scoped execution & security event sequences |
| `search_memory` | `SearchInput` (`query`) | Hybrid FTS + pgvector results across all 14 project RAG collections |
| `approved_documentation` | `SearchInput` (`query`) | Hybrid search filtered to `project_docs`, `scanner_docs`, `tool_docs`, `advisories` |
| `remediation_status` | `RemediationInput` (`proposal_id`) | Proposal state, validation checks, approval expiry, verification outcome |

