# Example: Multi-Service Monorepo Project

Walkthrough grounded in [examples/phase3/multi/](../../examples/phase3/multi/) (`backend` Python FastAPI + `frontend` Node.js) and the monorepo multi-service fixture tree (`services/api/tests/fixtures/multi/`).

## 1. Multi-Service Discovery (`project_services`)

- When a repository contains multiple manifests or a `compose.yaml` / `docker-compose.yml` file (`COMPOSE` set in `detection.py`), Detector v2.0.0 indexes distinct service candidates (`project_services` rows) with per-service root paths, languages, frameworks, and Dockerfiles.
- Users can either bind a project to a specific monorepo subdirectory (`root`, e.g., `apps/web` or `services/api`) or analyze multiple services together.

## 2. Combined Pipeline & Container Assessment

- **`Hadolint`** automatically fans out (up to `8` detected Dockerfiles per repository) so both `backend/Dockerfile` and `frontend/Dockerfile` receive independent lint stages.
- **`Trivy`**, **`Grype`**, **`Semgrep`**, **`Bandit`** (if Python component exists), and **`Gosec`** (if Go component exists) all merge normalized findings into the unified project Security Center keyed by relative file path (`backend/app.py`, `frontend/package.json`).

