# Developer Setup Guide

Set up an efficient edit-lint-test loop for contributing to **DevSecOps Project** across frontend and backend services.

## Recommended Local Tooling

- **Docker Engine + Compose v2:** Required to run PostgreSQL 18 + pgvector 0.8.2, Redis 7.4, and real internal service integration tests cleanly.
- **Node.js `22.x` (`^22.12 || >=24`):** Local `npm run check`, `npm run lint`, Vitest unit tests, and Playwright runs inside `apps/web`.
- **Python `3.12` + `ruff`:** Fast local IDE autocompletion, compile verification, and lint formatting matching CI.

## Booting Development Infrastructure

```bash
./infra/scripts/setup-dev.sh     # or .\infra\scripts\setup-dev.ps1 on Windows
docker compose up --build --wait
```

## Fast Edit-Test Cycles

### Frontend (`apps/web`)
```bash
cd apps/web
npm ci
npm run check         # tsc --noEmit
npm run lint          # eslint . (enforces react-hooks/set-state-in-effect)
npm test              # vitest run
npm run build         # vite build production verify
```
Rebuild only the `web` Nginx container after UI changes:
```bash
docker compose up -d --build web
```

### Backend (`services/api`)
Run Ruff linter & compile check directly on host (or container):
```bash
python -m compileall -q services/api migrations
ruff check services/api migrations
```
Run full integration test suite against real PostgreSQL (`test` profile):
```bash
docker compose --profile test run --rm api-test pytest -q
```
Rebuild Python microservices after backend edits:
```bash
docker compose up -d --build api ai-worker source vault remediation-writer ai-gateway executor
```

