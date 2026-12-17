# Testing Guide

**DevSecOps Project** enforces automated checks across Python unit/integration tests, real PostgreSQL migration/RLS verification, static linters, frontend unit tests, and Playwright Chromium journeys.

## Complete Test Inventory in Repository

| Suite | Runner | Observed Test Files & Case Counts | Scope Covered |
| --- | --- | --- | --- |
| **Backend Integration** | `pytest 9.0.2` (against real Postgres 18) | `7` files (`57` `def test_` functions): `test_foundation.py` (`8`), `test_phase2.py` (`12`), `test_phase3.py` (`8`), `test_phase4.py` (`5`), `test_phase5.py` (`8`), `test_phase6.py` (`4`), `test_github_byo.py` (`12`) | Multi-tenant auth/RLS, Vault/source detection, DAG & fixture execution, 10 scanners & redaction, MCP/RAG/agents, remediation approvals/Git refs, GitHub Actions sync & OIDC |
| **Frontend Unit Tests** | `Vitest 4.1.12` + `@testing-library/react` | `src/components/shared.test.tsx` (`4` tests) | Shared UI components & rendering contracts |
| **Browser E2E Tests** | `Playwright 1.65.2` (Chromium) | `7` `.spec.ts` files (`13` tests): `foundation.spec.ts` (`2`), `repository-onboarding.spec.ts` (`2`), `pipeline.spec.ts` (`4`), `security.spec.ts` (`1`), `agents.spec.ts` (`1`), `remediation.spec.ts` (`2`), `github-byo.spec.ts` (`1`) | Full end-to-end user workflows, light/dark responsiveness (`360/768/1440px`), Monaco diff, React Flow builder, AI providers |
| **CI Pipeline Gates** | `.github/workflows/deploy-ec2.yml` | Web (`eslint`, `vitest`, `tsc --noEmit`, `vite build`) + Python (`compileall`, `ruff`) | Executed automatically on every push to `main` prior to EC2 deploy |

## Commands

```bash
# Backend integration tests (runs inside isolated test Compose profile)
docker compose --profile test run --rm api-test pytest -q

# Backend syntax & lint
python -m compileall -q services/api migrations
ruff check services/api migrations

# Frontend static, unit & build checks
cd apps/web
npm run lint && npm test && npm run check && npm run build

# Playwright E2E (requires stack running at https://localhost:8443)
cd apps/web
npx playwright test --reporter=list
```

