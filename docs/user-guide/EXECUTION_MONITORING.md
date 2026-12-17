# Execution Monitoring & Failure Analysis

The **Execution Page** (`/workspaces/:id/projects/:projectId/executions/:runId`, implemented in `apps/web/src/pipelines/execution.tsx`) tracks live pipeline progress across stages, graphs, logs, artifacts, findings, and automated failure triage.

![Execution Logs Desktop](../screenshots/phase3/execution-logs-desktop.png)

## Tracking Surfaces

1. **Overall Pipeline & Stage Progress:**
   - Displays live overall completion progress bar (`succeeded / total stages`), stage counts (`Completed`, `Running`, `Failed`, `Blocked`, `Pending`), and GitHub Actions run status (`queued`, `in_progress`, `completed`).
   - Interactive **Stage Flow Graph (`@xyflow/react`)** highlights active/failed nodes and animates transitions as `execution_events` stream over SSE (`/executions/{run_id}/stream`).
2. **Stage Failure Analysis & Action Report:**
   When one or more stages fail or block, a dedicated diagnostic panel surfaces:
   - **Stage Error & Why It Failed:** Failed GitHub step names, exit codes, and blocking reason, with a direct **Inspect stage logs** shortcut.
   - **Stage-Fix Agent Analysis:** One-click **Launch Agent (`<stage>`)** or view linked root-cause results (`Open full agent report`).
   - **Remediation & Direct Actions:** One-click **Launch Remediation**, **Rerun failed jobs**, **Rerun workflow**, **Edit pipeline**, and **Open in Terminal**.
3. **Logs Tab (`Logs`):**
   - Filterable by stage dropdown and severity level (`info`, `error`), searchable in-memory, supports cursor pagination (`after=`), live follow pause/resume, full-screen expansion, and log download (`/executions/{run_id}/logs/download`).
   - GitHub Actions runs automatically backfill per-job console output (`_ingest_job_logs` / `backfill_missing_logs` in `github_reconcile.py`) even if a stage failed before artifacts uploaded.
4. **Test Results, Artifacts & Configuration Tabs:**
   - Inspect parsed unit/integration counts (`passed`, `failed`, `skipped`), download unexpired artifacts (`/executions/{run_id}/artifacts/{artifact_id}`), and audit the exact `configuration_version` and `execution_policy` snapshot bound to the run.

