# Agent Orchestration & Lifecycle

Multi-agent orchestration executes asynchronously inside `ai-worker` (`services/api/devsecops/agents/worker.py` and `orchestrator.py`) backed by PostgreSQL task locking and Redis SSE wakeups.

## 1. Investigation Triggers (`contracts.py`)

Investigations launch under one of ten typed `Trigger` modes:
- **User-Initiated:** `manual` (Run/Finding triage button, Stage-Fix trigger, CLI `ai analyze`), `assistant` (contextual Q&A), `readiness` (pre-release check), `repository`.
- **Automatic Event-Driven (when `automatic: true`):** `run_failed`, `build_failed`, `test_failed`, `scan_completed`, `critical_finding`, `gate_blocked`.

## 2. State Machine & Execution Flow

1. **Enqueue (`POST /projects/{id}/ai/investigations`):** API checks RBAC, verifies an enabled AI provider (`gateway`), creates an `ai_investigations` row + `ai_tasks` queue entry, and returns HTTP `201` immediately.
2. **Claim & Lock (`ai-worker`):** Worker claims queued tasks atomically, evaluates workspace/project daily token (`daily_tokens`) and cost (`daily_cost_micros`) budgets, and opens a scoped evidence context (`Scope`).
3. **Bounded Tool Loop:** Agents call authorized MCP tools up to `tool_limit` (default `15`, max `24`), remaining strictly inside `deadline_seconds` (default `140s`, max `300s`).
4. **Provider Fallback:** If the primary provider (`default` or per-agent `overrides[agent]`) returns a transient rate-limit/timeout/upstream error (`provider_unavailable`, `provider_timeout`, `provider_rate_limited`), orchestration retries up to `retries` (`0..2`) or seamlessly routes to the configured `fallback` provider (`catalog.py`).
5. **Streaming & Cancellation:** Every agent step appends to `ai_events` and wakes SSE subscribers (`/investigations/{id}/stream`). Clicking **Cancel** sets task cancellation cleanly across API and gateway disconnect watchers (`watch_disconnect`).
6. **Verified Output Recording:** Outputs exceeding `source_exists()` citation checks persist under `ai_investigations`, while errors from gateway/provider failures surface cleanly in the UI without crashing the worker loop.

