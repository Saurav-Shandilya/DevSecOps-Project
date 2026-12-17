# Technology Stack & Architecture Rationales

Every version listed below was directly inspected from repository dependency manifests, Dockerfiles, and Compose configuration.

## Complete Component Version Matrix

### Frontend (`apps/web/package.json`, `apps/web/Dockerfile`)

| Layer | Package / Tool | Version | Why Chosen & Tradeoff |
| --- | --- | --- | --- |
| Build Base | `node:22-bookworm-slim` / Vite | `22` / `7.3.8` | Fast ESM HMR and lean production chunks served by Nginx; multi-stage build leaves zero Node binaries in production runtime image. |
| UI Framework | `react` / `react-dom` / `typescript` | `19.2.3` / `5.9.3` | Strong component typing (`strict` `tsc --noEmit`) with clean hooks ergonomics; requires careful adherence to React Hooks ESLint rules. |
| Routing & Data | `react-router-dom` / `@tanstack/react-query` | `7.18.7` / `5.90.12` | URL-addressable multi-tenant state (`/workspaces/:id/...`) plus declarative refetching and cache invalidation. |
| DAG Canvas | `@xyflow/react` | `13.0.3` | Mature interactive node/edge visualization for both builder authoring and live execution stage monitoring. |
| Code & Diff UI | `@monaco-editor/react` / `monaco-editor` | `4.7.0` / `0.53.0` | VS Code-grade YAML editing and read-only side-by-side remediation diffs; larger initial chunk offset by lazy route loading. |
| Styling & Dialogs | `tailwindcss` / `@radix-ui/react-dialog` | `4.1.18` / `1.1.15` | CSS variable semantic tokens for light/dark contrast compliance + WCAG-friendly accessible modal focus trapping. |
| Charts & Icons | `recharts` / `lucide-react` | `3.11.3` / `0.562.0` | Lightweight declarative charts and crisp tree-shakeable SVG icons. |
| Fonts | `@fontsource-variable/geist` / `jetbrains-mono` | `5.2.8` | Self-hosted WOFF2 fonts eliminate external CDN font requests, satisfying strict Nginx `font-src 'self'` CSP. |

### Backend & Workers (`services/api/requirements*.txt`, `services/api/Dockerfile`)

| Layer | Package / Tool | Version | Why Chosen & Tradeoff |
| --- | --- | --- | --- |
| Runtime & API | `python:3.12-slim-bookworm` / `fastapi` / `uvicorn` | `3.12` / `0.166.0` / `0.38.0` | Async-capable HTTP/SSE serving and Pydantic schema enforcement; same codebase powers internal microservices cleanly. |
| Persistence | `sqlalchemy` / `alembic` / `psycopg[binary]` | `2.0.45` / `1.17.2` / `3.3.2` | Explicit SQL transaction control required for `SET LOCAL` tenant context variables (`app.organization_id`), advisory locks, and RLS. |
| HTTP & Config | `httpx` / `pydantic-settings` / `PyYAML` | `0.28.1` / `2.14.2` / `6.0.3` | Async connection pooling for external GitHub/GitLab/AI providers and strict workflow YAML serialization. |
| Cryptography | `argon2-cffi` / `cryptography` / `PyNaCl` | `25.1.0` / `51.0.1` / `1.6.2` | Memory-hard password hashing (`Argon2id`), AES-256-GCM envelope vaulting with AAD bindings, and webhook/GitHub secret operations. |
| Workflow Linter | `actionlint` | `1.7.12` | Catches invalid GitHub Actions expressions, job dependencies, and step schemas statically prior to synchronization. |

### Data, Messaging & Proxy (`compose.yaml`)

| Layer | Image / Package | Version | Why Chosen & Tradeoff |
| --- | --- | --- | --- |
| Relational + Vector DB | `pgvector/pgvector:0.8.2-pg18-bookworm` | PostgreSQL `18` / `pgvector 0.8.2` | Unifies relational ACID ledgers, forced Row-Level Security, full-text search (`ts_rank_cd`), and vector cosine similarity in a single operational datastore—avoiding dual-write consistency drift with an external vector DB. |
| Ephemeral Cache / Bus | `redis:7.4-alpine` (`redis-py 7.1.0`) | `7.4` | Atomic sliding-window auth rate limiting and low-latency Pub/Sub notifications for SSE execution/investigation wakeups. |
| Edge Proxy | `nginx:1.28-alpine` | `1.28` | Terminates TLS, serves compressed SPA assets, enforces CSP/security headers, and proxies `/api/` and `/webhooks/` with SSE buffering disabled. |

### Scanners & Quality Assurance (`services/worker/Dockerfile.scanners`, `github_workflow.py`, dev deps)

- **SAST & Secrets:** `Semgrep 1.145.0`, `Bandit 1.9.2`, `Gosec 2.22.11`, `Gitleaks 8.24.3`
- **SCA, Container & SBOM:** `Trivy 0.67.2`, `Grype 0.121.3`, `Hadolint 2.14.0`, `Syft 1.54.1`, `Snyk 1.1296.2`
- **DAST:** `OWASP ZAP 2.16.1` (GitHub Actions) / `2.17.0` (worker default)
- **QA:** `pytest 9.0.2`, `ruff 0.14.10`, `vitest 4.1.12`, `@testing-library/react 16.3.1`, `playwright 1.65.2`, `eslint 9.39.2`

