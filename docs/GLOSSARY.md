# Glossary

Canonical terminology used across **DevSecOps Project** code, schemas, and documentation:

| Term | Definition |
| --- | --- |
| **Approval Binding** | Cryptographic tuple bound to an `Approval` record containing exact `scope`, `patch_sha256`, `base_commit`, `action`, `configuration_revision`, `pipeline_version`, and `policy_revision` (`remediation/governance.py`). Prevents time-of-check vs. time-of-use tampering. |
| **BYO AI (Bring Your Own AI)** | Workspace model catalog (`ai_model_providers`) allowing teams to bring API keys for OpenRouter, OpenAI, Gemini, Anthropic, DeepSeek, Groq, Azure OpenAI, or self-hosted endpoints with per-agent model overrides. |
| **Canonical Pipeline Graph** | Database-backed directed acyclic graph (`pipeline_definitions`, `pipeline_versions`, `pipeline_stages`, `pipeline_stage_dependencies`) representing stages across 8 logical phases independently of CI vendor syntax. |
| **Control Plane** | The DevSecOps Project API, workers, UI, Vault, and PostgreSQL ledger that synthesize plans, enforce policy, track findings, and govern approvals—separated cleanly from external CI runners. |
| **Coverage Gap / Missing Coverage** | Condition recorded when an expected scanner (e.g., `trivy-image`, `semgrep`) did not execute cleanly or lacked an approved input subject (`scope`, `database`), blocking automatic security sign-off or finding resolution. |
| **Detector v2.0.0** | In-memory bounded snapshot analyzer (`repositories/detection.py`) scanning repository archives up to `24 MiB` compressed / `96 MiB` expanded / `8000` files. |
| **Envelope Sealing (`vault`)** | AES-256-GCM encryption performed exclusively by the internal `vault` service, binding ciphertext to `(purpose, organization_id, subject_id)` AAD context. |
| **Execution Plane** | Where untrusted repository build, test, and scanner code actually runs—primarily **GitHub Actions** (`ubuntu-24.04` or `self-hosted` runner group) or the local `executor` worker sandbox. |
| **Forced RLS (Row-Level Security)** | PostgreSQL `FORCE ROW LEVEL SECURITY` enforced on tenant tables (`app.organization_id`), ensuring even table owners obey tenant filtering inside runtime transactions. |
| **Level 2 Semi-Autonomous AI** | AI operating tier where agents autonomously read bounded evidence, investigate failures, and propose patches, while humans retain mandatory approval authority over repository modifications and production deployments. |
| **MCP (Model Context Protocol)** | Standardized read-only tool interface (`/api/v1/organizations/{org}/projects/{proj}/ai/mcp`) exposing 17 bounded SQL/file evidence tools to AI agents. |
| **OIDC Delivery Authorization** | Short-lived deployment binding (`delivery_authorizations`, `pipelines/oidc.py`) verifying signed GitHub OIDC JWT claims against exact commit SHA, branch, repository, environment, and pre-approved deployment ID. |
| **Provenance (`image_digest` / `subject_digest`)** | Immutable cryptographic SHA-256 hashes recording the exact scanner container image and built OCI subject tar/image inspected for a security report. |
| **RAG Memory (`ai_documents`)** | Tenant- and project-scoped hybrid knowledge base combining PostgreSQL `ts_rank_cd` keyword ranking with `pgvector` cosine vector similarity across 14 collections. |
| **Write-Only Secret** | Environment variable (`environment_variables` with `is_secret=True`) or integration/AI API key whose plaintext value is encrypted at write time and never returned via any read API, UI field, log stream, or LLM prompt. |

