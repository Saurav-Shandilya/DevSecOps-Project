# Adding New AI Agents

Extending the multi-agent roster requires updating typed contracts, tool bindings, orchestrator routing, and frontend routing selectors consistently.

## Step-by-Step Implementation Checklist

1. **Register Agent Literal (`services/api/devsecops/agents/contracts.py`):**
   - Append the agent slug to `Agent = Literal[...]` and `AGENTS = (...)`.
   - Adjust `Routing.overrides` `max_length` in `agents/catalog.py` if total overridable agents exceeds `9`.
2. **Assign Least-Privilege MCP Tools (`services/api/devsecops/agents/evidence.py`):**
   - Add `<new_agent>: ("tool_a", "tool_b", ...)` to `AGENT_TOOLS`. Remember every tool in `TOOLS` must remain strictly read-only (`readOnlyHint: True`), enforce `statement_timeout`, and apply `redact()`.
3. **Update Routing & Prompt Instructions (`services/api/devsecops/agents/orchestrator.py`):**
   - Add specialized domain prompt instructions and map triggers (`manual`, `run_failed`, `scan_completed`, etc.) to invoke your new agent cleanly.
4. **Update Frontend Catalog (`apps/web/src/pipelines/types.ts` & `apps/web/src/agents/`):**
   - Add the new agent key to TypeScript union types so **AI Settings -> Per-Agent Model Overrides** renders it properly.
5. **Verify (`pytest` & `tsc --noEmit`):**
   - Write an authorization/citation test in `services/api/tests/test_phase5.py` confirming cross-tenant isolation and valid `evidence_id` citations.

