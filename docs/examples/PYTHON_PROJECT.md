# Example: Python Project

Walkthrough grounded in [examples/phase3/python/](../../examples/phase3/python/) and the repository's own `services/api` Python backend.

## 1. Stack Detection (`detection.py`)

- Recognizes `pyproject.toml`, `requirements.txt`, `Pipfile`, `setup.py`, `uv.lock`, `poetry.lock`, `pytest.ini`, and Django `manage.py`.
- Identifies web frameworks (`FastAPI`, `Flask`, `Django`) and extracts `os.getenv(...)` / `os.environ[...]` configuration keys automatically.

## 2. Python-Specific Security Profile (`scanning/catalog.py`)

- Automatically attaches **`Bandit 1.9.2`** (`bandit -r /src --ignore-nosec`) alongside `Semgrep`, `Gitleaks`, `Trivy`, `Grype`, and `Syft`.
- Web backends (`FastAPI`/`Flask`/`Django`) paired with a `Dockerfile` also trigger **`Hadolint`**, **`Trivy image`**, **`Grype image`**, and **`OWASP ZAP (passive)`** against the container health endpoint.

## 3. Typical Workflow Run Lifecycle

1. Connect GitHub repo containing `pyproject.toml` and tests (`pytest`).
2. Confirm inferred Python runtime (`python:3.12`) and test command in Step 2 Onboarding.
3. Review generated `.github/workflows/devsecops.yml` and trigger **Direct Push & Run**.
4. Inspect parsed `pytest` pass/fail counts under **Test Results** and AST issues from Bandit/Semgrep under **Security Center**.

