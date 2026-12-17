# Event-Driven Architecture & Real-Time Streaming

**DevSecOps Project** pairs durable PostgreSQL event logs with low-latency Redis Pub/Sub notifications and cursor-resumable Server-Sent Events (SSE) so UI clients never lose log lines or status transitions across page reloads or reconnects.

## 1. Durable Execution & AI Event Ledgers

- **`execution_events` & `execution_logs`:** Every stage state change, policy gate evaluation, and console log batch appends monotonically ordered sequence numbers (`sequence`) scoped to `(organization_id, project_id, run_id)`.
- **`ai_events` & `ai_tasks`:** Multi-agent orchestrations insert persistent task rows (`ai_tasks`) and structured trace events (`ai_events`) tracking agent transitions, tool invocations, citations, and termination states.
- **`remediation_events` & `delivery_events`:** Immutable timelines for proposal generation, human decisions, branch commits, verification comparisons, and rollout health probes.

## 2. Asynchronous Queue Processing (`ai-worker`)

- Rather than blocking HTTP handlers for multi-turn LLM inference, FastAPI enqueues rows into `ai_tasks` and returns HTTP `201`.
- `ai-worker` (`services/api/devsecops/agents/worker.py`) polls queued tasks transactionally, claims work under PostgreSQL row locks, invokes specialized agents with bounded MCP timeouts (`3s` SQL `statement_timeout`), and writes outputs back atomically.
- Automatic event routing scans recent `execution_events` (`run_failed`, `build_failed`, `test_failed`, `scan_completed`, `critical_finding`, `gate_blocked`) and automatically triggers investigations when enabled on the workspace/project profile.

## 3. Redis Pub/Sub Wakeups & SSE Cursor Streaming

- When `api` or workers commit new `execution_events` / `execution_logs` / `ai_events`, `wake()` publishes a lightweight notification onto Redis `WAKE_CHANNEL`.
- FastAPI SSE endpoints (`/executions/{run_id}/stream`, `/investigations/{id}/stream`) listen on Redis and stream new records starting strictly from the client's last `after` cursor sequence—falling back gracefully to periodic database polling if Redis is momentarily unavailable.

## 4. Webhook Ingress & Periodic Reconciliation (`github_reconcile.py`)

- **Ingress Push:** GitHub delivers signed webhook events (`workflow_run`, `workflow_job`, `check_run`) to `POST /webhooks/github`, verified via `vault` (`/v1/verify-webhook`) and deduplicated in `github_app_deliveries`.
- **Background Reconciler Pull:** Even if webhooks are delayed or localhost runs behind NAT without `WEBHOOK_PUBLIC_ORIGIN`, `github_reconcile.py` polls active GitHub runs, synchronizes job/step states, backfills missing job logs (`backfill_missing_logs`), and downloads scanner ZIP artifacts automatically.

