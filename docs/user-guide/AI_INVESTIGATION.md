# AI Investigation & Assistant

The **AI Agents** workspace (`/workspaces/:id/agents`) coordinates automated and on-demand multi-agent investigations across pipeline failures, security alerts, release blockers, and deployment anomalies.

![Investigation Orchestration](../screenshots/phase5/investigation-orchestration.png)

## Launching an Investigation

- **From Execution Page:** Click **Launch Agent** inside the Stage Failure Analysis panel or **AI Analysis** tab (`POST /projects/{project_id}/ai/investigations`).
- **From Contextual Assistant (`/workspaces/:id/agents/assistant`):** Ask natural-language questions scoped to a project, execution run, finding, or deployment.
- **Automatic Event Routing:** When `automatic: true` is enabled on the workspace/project AI profile, `ai-worker` picks up `run_failed`, `build_failed`, `test_failed`, `scan_completed`, `critical_finding`, and `gate_blocked` events automatically.

## Reading Investigation Output

Every investigation streams live updates via SSE (`/investigations/{id}/stream`) and separates verified facts from speculation:
1. **Observations (`evidence_ids`):** Statements strictly linked to fetched MCP evidence rows (specific log sequence lines, pinned repository file excerpts, test counters, or scanner reports).
2. **Hypotheses:** Unverified inferences clearly labeled as hypotheses alongside supporting evidence IDs.
3. **Recommended Next Actions:** Structured actionable steps linking to remediation, policy, or rerun controls.
4. **Agent Execution Graph & Tool Drawer:** Visualize which specialized agent (`planner`, `build`, `test`, `security`, etc.) invoked each MCP tool (`pipeline_logs`, `pinned_repository_file`, `search_memory`, etc.), total token usage, and duration.

![Agent Tool Drawer](../screenshots/phase5/agent-tool-drawer.png)

