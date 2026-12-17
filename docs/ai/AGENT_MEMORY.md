# Agent Memory & Knowledge Retention

Project memory (`ai_documents`) enables AI agents to recall repository runbooks, security advisories, approved suppressions, and **independently verified remediations** across runs without leaking knowledge across tenants or projects.

## The 14 Scoped Collections (`memory.py`)

| Collection Category | Collection Names |
| --- | --- |
| **Approved Documentation & Reference** (`documentation_only` filter) | `project_docs`, `scanner_docs`, `tool_docs`, `advisories` |
| **Execution & Triage History** | `run_failures`, `remediation_history`, `incident_notes`, `release_notes` |
| **Verified Outcome Memory** (Written by `verification.py` only after passing re-runs) | `verified_build_fixes`, `verified_test_fixes`, `verified_dependency_fixes`, `verified_config_fixes`, `verified_dockerfile_fixes`, `verified_remediations` |

## Chunking, Redaction & Retention

- **Ingestion (`Ingest` contract):** Documents are cleaned via `redact()`, split on newline boundaries into deterministic chunks capped at **`1050` characters** (`chunks()`), and written with provenance `origin` metadata.
- **Explicit Expiration (`retain_days`):** Every document stores `expires_at` (configurable `1..90` days, updated via `PUT /memory/{document_id}/retention` or deleted immediately via `DELETE /memory/{document_id}`). Queries automatically exclude expired rows (`expires_at > now()`).
- **Verified Learning Loop:** Only remediations confirmed by an independent validation rerun (`verification.state == "verified"`) write entries into the `verified_*` collections—ensuring unverified or rejected AI drafts never pollute future agent recommendations.

