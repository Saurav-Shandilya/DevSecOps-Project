# Architectural Design Decisions

Key engineering decisions recorded in the repository architecture and domain modules, along with concrete alternatives and tradeoffs.

## 1. Control Plane Over Existing CI (GitHub Actions) vs. Custom Hosted CI Cloud
- **Decision:** Orchestrate native `.github/workflows/devsecops.yml` workflows on GitHub Actions alongside a secondary isolated local fixture executor (`services/worker`).
- **Rationale:** Teams already trust and pay for GitHub Actions compute runners and marketplace caching. Acting as the intelligent control plane eliminates multi-tenant VM scheduling liability while preserving complete governance, DAG compilation, scanner normalization, and AI triage.
- **Tradeoff:** Relies on GitHub API rate limits and webhook/reconciliation latency (~30s fallback tick when webhooks are offline).

## 2. PostgreSQL 18 + `pgvector` Unified Store vs. Separate Vector Database
- **Decision:** Store RAG chunks and embeddings in `ai_documents` inside the primary PostgreSQL database (`pgvector 0.8.2`).
- **Rationale:** Guarantees ACID consistency with `projects`, `organizations`, and `remediation_attempts` while enforcing identical **forced Row-Level Security (`FORCE ROW LEVEL SECURITY`)** across both SQL queries and vector cosine similarity (`<=>`). Eliminates cross-database deletion lag when documents expire (`expires_at`).
- **Tradeoff:** Extreme billion-vector multi-shard scaling would eventually require dedicated read replicas or partitioned vector indexes; well-suited for project/workspace DevSecOps corpora.

## 3. Separate Boundary Microservices Sharing One Typed Python Package
- **Decision:** Deploy `api`, `vault`, `source`, `ai-gateway`, `executor`, and `remediation-writer` as distinct FastAPI containers from a single repository (`services/api/devsecops/`).
- **Rationale:** Achieves strict network & credential isolation (`vault` has no DB access; `api` holds no `VAULT_MASTER_KEY`; `ai-gateway` only redeems `AI_VAULT_TOKEN`) without duplicating Pydantic models or maintaining six fragmented repositories.
- **Tradeoff:** Docker builds share base dependency layers; careful discipline is required to keep imports modular cleanly per container role.

## 4. Read-Only MCP Tools (`readOnlyHint: True`) + Separated Cryptographic Remediation Flow
- **Decision:** Expose 17 read-only evidence tools to AI investigation agents and route mutations exclusively through `remediation/proposals.py` -> human `Approval Center` -> `remediation-writer` / `source`.
- **Rationale:** Prevents prompt-injection attacks hidden inside malicious commit messages, scanner logs, or dependency descriptions from triggering repository pushes or secret leaks directly inside an agent tool loop.

## 5. Self-Hosted Fonts & Strict Nginx CSP
- **Decision:** Bundle `@fontsource-variable/geist`, `@fontsource-variable/jetbrains-mono`, and `monaco-editor` directly inside `apps/web` rather than loading from CDNs.
- **Rationale:** Enables strict Nginx CSP (`font-src 'self'`, `style-src 'self'`) verified against headless Chromium and avoids air-gapped or private enterprise font breakage.

