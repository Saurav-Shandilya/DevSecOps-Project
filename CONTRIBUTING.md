# Contributing to DevSecOps Project

Thank you for your interest in contributing to **DevSecOps Project**. Because this codebase enforces strict tenant isolation, write-only secret handling, and evidence-grounded AI boundaries, please follow these engineering rules before opening a pull request.

## Core Engineering Rules

1. **Maintain Trust Boundaries ([ARCHITECTURE.md](ARCHITECTURE.md), [SECURITY.md](SECURITY.md)):**
   - Never log, return over HTTP, pass in AI prompts, or store plaintext tokens in normal tables. All secrets enter through `vault` using purpose/org/subject envelope bindings.
   - Apply backend workspace authorization (`Scope`, `ScopedProject`, RBAC role checks) on every route, lookup, SSE stream, and async task.
   - Carry `organization_id` and `project_id` explicitly across migrations, queries, and PostgreSQL Row-Level Security (RLS) policies.
2. **Test Against Real PostgreSQL:**
   - Do not substitute SQLite for migration, transaction, lock, or RLS verification tests. Use `docker compose --profile test run --rm api-test pytest -q` or a PostgreSQL 18 + pgvector 0.8.2 instance.
3. **Preserve Migrations & Phase Integrity:**
   - Never edit an already-applied Alembic migration revision. Add a new ordered revision in `migrations/versions/`.
   - Preserve existing phase acceptance tables and historical verification evidence in [PLAN.md](PLAN.md) and [TESTING.md](TESTING.md).
4. **Human-in-the-Loop Governance:**
   - AI tools under `services/api/devsecops/agents/evidence.py` must remain read-only (`readOnlyHint: True`). Any source modification, release, or production deployment must pass explicit human approval bound to immutable SHA digests.

## Local Development Workflow

1. Fork or clone the repository:
   ```bash
   git clone https://github.com/Saurav-Shandilya/DevSecOps-Project.git
   cd DevSecOps-Project
   ```
2. Generate local `.env` secrets and self-signed TLS certificates:
   - Linux/macOS: `./infra/scripts/setup-dev.sh`
   - Windows PowerShell: `.\infra\scripts\setup-dev.ps1`
3. Boot the Compose stack:
   ```bash
   docker compose up --build --wait
   ```

## Checks Required Before Opening a Pull Request

GitHub Actions (`.github/workflows/deploy-ec2.yml`) runs these verification checks on every push:

### Frontend (`apps/web`)
```bash
cd apps/web
npm ci
npm run lint          # ESLint + React Hooks rules
npm test              # Vitest unit tests
npm run check         # tsc --noEmit strict TypeScript check
npm run build         # Vite production bundle
```

### Backend (`services/api` and `migrations`)
```bash
python -m compileall -q services/api migrations
ruff check services/api migrations
docker compose --profile test run --rm api-test pytest -q
```

### Database Migrations
Verify forward and backward migration cleanliness whenever modifying SQLAlchemy models:
```bash
docker compose run --rm migrate sh -c "alembic upgrade head"
```

### Documentation Updates
If your change alters API contracts, trust boundaries, database tables, environment variables, or scanner rules, update the corresponding documentation under root and `docs/`.

## Commit & Pull Request Guidelines

- Use clear, scoped imperative commit messages (e.g., `docs: add comprehensive project documentation`, `fix(pipelines): avoid duplicate workflow dispatch on sync commits`).
- Ensure no secrets, API keys, `.env` files, or private certificates are staged in your diff (`git status`, `git diff --cached`).
- Summarize implemented behavior, changed files, and test commands actually run in your PR description.

## Reporting Security Issues

Do **not** report security vulnerabilities, exposed secrets, or bypass findings via public GitHub issues. Follow the disclosure guidance in [SECURITY.md](SECURITY.md).

