# Troubleshooting Guide

Common operational issues observed during setup and usage along with their verified fixes.

## 1. Windows Docker Named Pipe Error
**Symptom:**
`open //./pipe/dockerDesktopLinuxEngine: The system cannot find the file specified.`
**Cause:** Docker Desktop is closed or the WSL 2 backend engine is not running.
**Fix:** Start **Docker Desktop**, enable **Settings -> General -> Use the WSL 2 based engine**, wait until `docker info` succeeds cleanly, then retry `docker compose up --build --wait`.

## 2. Database Migration Column/Table Already Exists
**Symptom:** `migrate-1` fails with `psycopg.errors.DuplicateColumn` or `DuplicateTable` after switching branches on an old local volume.
**Fix:** Reset stale local volumes if no important data needs preserving:
```bash
docker compose down -v --remove-orphans
docker compose up --build --wait
```
Or check schema version via `docker compose run --rm migrate sh -c "alembic current"`.

## 3. `PUBLIC_ORIGIN` Startup Failure
**Symptom:** `api` exits immediately with `ValidationError: PUBLIC_ORIGIN must be an HTTPS origin without a trailing slash`.
**Fix:** Edit `.env` so `PUBLIC_ORIGIN=https://your-host:8443` has `https://`, a valid hostname/IP, optional port, and **no trailing `/`**. Restart with `docker compose up -d api`.

## 4. Browser Console `Content Security Policy` Error or Blank Fonts
**Symptom:** Browser rejects Google Fonts or external scripts due to `font-src 'self'` or `style-src 'self'`.
**Cause:** Cached old index bundle or browser extension injecting external stylesheets. Notice `apps/web` self-hosts Geist and JetBrains Mono via `@fontsource-variable/*`.
**Fix:** Rebuild `web` without cache (`docker compose build --no-cache web && docker compose up -d web`) and perform a hard browser refresh (`Ctrl+Shift+R`).

## 5. GitHub Workflow Pushes Triggered Duplicate Workflow Runs
**Symptom:** Syncing `.github/workflows/devsecops.yml` fired multiple runs on GitHub Actions.
**Cause / Behavior:** Earlier versions pushed without `[skip ci]`. Current `github_actions.py` and `providers.py` append `[skip ci]` to platform sync/remediation commits and `github_workflow.py` adds `paths-ignore: [".github/workflows/**"]`.
**Fix:** Regenerate/re-sync your `.github/workflows/devsecops.yml` from Step 3 of the Pipeline Builder so your repository has the updated `paths-ignore` trigger rules.

## 6. AI Provider Probe Returns `provider_endpoint_denied`
**Symptom:** Saving OpenRouter, Azure OpenAI, or local Ollama/LM Studio returns HTTP `422 provider_endpoint_denied`.
**Fix:**
- Hosted catalog providers (`openrouter`, `openai`, `gemini`, `anthropic`, `deepseek`, `groq`) must leave the custom endpoint field blank (or match exact built-in `DEFAULT_ENDPOINT` in `providers.py`).
- `lm-studio` endpoints must end with `/v1` and their origin must be listed in `AI_LOCAL_MODEL_ORIGINS`.
- `ollama` endpoints must have **no path** (e.g. `http://host.docker.internal:11434`) and be listed in `AI_LOCAL_MODEL_ORIGINS`.
- `azure-openai` must end with `/openai/v1` and be listed in `AI_APPROVED_ORIGINS`.

## 7. Remediation `Apply` Fails with `github_file_path_invalid` or `self_approval_denied`
**Symptom:** Remediation UI stays `Blocked` on GitHub projects or rejects sole-developer approval.
**Fix:** Ensure your API container is rebuilt with the latest `remediation/proposals.py` (which strips leading `/` and searches candidate paths via `_github_target_candidates`) and `remediation/governance.py` (which allows sole workspace managers to approve when `manager_count == 1`).

## 8. Execution Logs Show `No log lines match these filters` on Failed GitHub Stage
**Symptom:** A failed GitHub stage lacks logs in the UI.
**Cause:** Webhook arrived before GitHub finalized job log ZIPs, or log backfill had only ingested passing runs.
**Fix:** Refresh the execution view or wait one 30s reconciliation tick—`github_reconcile.py` (`backfill_missing_logs`) downloads job logs for all completed/failed non-unavailable stages automatically. You can also click **Cancel / Rerun** or inspect `docker compose logs api` for GitHub API rate-limit messages.

