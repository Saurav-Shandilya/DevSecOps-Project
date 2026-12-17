# Evidence-Based Root Cause Analysis (RCA)

When a pipeline stage fails, a test regresses, or a high-severity vulnerability blocks release, **DevSecOps Project** builds root cause reports backed exclusively by verifiable evidence citations.

## How Investigations Ground Every Claim

1. **Context Locking (`Scope`):** An investigation is pinned to `(organization_id, project_id)` and optionally exact `(run_id, finding_id, deployment_id)`.
2. **Evidence Acquisition:** Agents invoke authorized read-only MCP tools (`pipeline_logs`, `test_reports`, `pinned_repository_file`, `security_findings`, `compare_executions`, `search_memory`). Every tool response records rows in `ai_evidence` with immutable UUIDs.
3. **Source Validation (`source_exists()`):** Before finalizing an answer, the orchestrator validates every `evidence_id` referenced in structured `observations` against live PostgreSQL rows and verifies non-expired artifact/memory bounds (`expires_at > now()`).
4. **Distinguishing Facts from Hypotheses:**
   - **Observations (`Reference`):** Direct citations (e.g., *"Build stage exited 1 with undefined symbol on `main.go:42`"* linked to log sequence UUID).
   - **Hypotheses (`Hypothesis`):** Reasoning connecting observations when multiple causes remain possible (marked explicitly as hypothesis with supporting evidence links).

## Stage-Fix Workflow From Execution UI

On any failed execution stage in the web dashboard (**Stage Failure Analysis & Action Report**), operators can view the exact failed GitHub step(s), click **Inspect stage logs** directly filtered to that stage, or trigger **Launch Agent (`<stage>`)** to synthesize a targeted root-cause card directly beside remediation controls.

