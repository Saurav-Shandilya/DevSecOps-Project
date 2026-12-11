# Agent orchestration and evidence

Phase 5 implements Level 2 automation. The platform investigates and recommends through read-only evidence tools. Existing authorization still governs pipeline execution, findings, and release decisions. Phase 6 adds evidence-bound remediation proposals and human approvals.

```mermaid
flowchart LR
    Pipeline["Stored pipeline and repository events"] --> Queue["PostgreSQL investigation queue"]
    Developer["Scoped user request"] --> Queue
    Queue --> Orchestrator["Private DAG worker"]
    Orchestrator --> Policy["Task permissions and budgets"]
    Orchestrator --> Agents["Specialized agent tasks"]
    Policy --> Registry["Authorized read-only tool registry"]
    Agents --> Registry
    MCP["Authenticated MCP client"] --> Registry
    Registry --> Evidence["Scoped platform records"]
    Registry --> Memory["PostgreSQL and pgvector"]
    Agents --> Gateway["Private model gateway"]
    Vault["Secrets broker"] --> Gateway
    Gateway --> Model["Ollama or approved hosted provider"]
    Gateway --> Validator["Structured output and citation validation"]
    Evidence --> Validator
    Validator --> Results["Investigation report and streamed task events"]
    Results --> Human["Human review"]
```

## Agents and evidence permissions

| Agent | Responsibility | Registered tools |
| --- | --- | --- |
| Planner | Review detected technologies and configuration gaps, coordinate follow-up and recommend checks. | Project metadata, policy evaluation, shared memory, approved documentation |
| Code | Review structural source evidence and localize a reported failure when a pinned file is available. | Pinned file, project metadata, build outcomes, categorized logs, approved documentation |
| Build | Explain failed build stages and suggest build validation. | Categorized logs, build outcomes, project metadata, execution comparison, pinned file |
| Test | Explain test results and compare prior executions. | Normalized test reports, categorized logs, execution comparison, pinned file |
| Security | Prioritize scanner-backed findings, affected components, observed fixes and rescans. | Findings, sanitized scanner reports, SBOM, pinned file, approved documentation |
| Release | Assess captured artifact and policy coverage. | Policy evaluation, artifact metadata, SBOM, scanner reports |
| Deployment | Identify readiness gaps using recorded configuration and policy. | Project metadata, policy evaluation, artifacts, approved documentation |
| Incident response | Correlate run events and historical results. | Execution events, comparison, shared memory, categorized logs |

The worker creates tasks from each trigger and runs a Python `graphlib` dependency graph. Independent agents start concurrently. Dependent agents receive structured handoffs and referenced evidence. The ledger records claims, attempt fences, state transitions, tool activity, validation, and token counts. The scheduler resumes expired claims within a fixed attempt limit. Configuration changes, user revocation, cancellation, and deadlines end authorization to continue.

Known project events are polled from existing committed records. A deterministic key prevents duplicate investigations for the same event. Workspace operators control automatic and manual analysis, agent activation, activity events, context, retries and token limits. Automatic investigations use the workspace manager who enabled the policy and recheck their role and project access.

## Models and budgets

Ollama is the local profile. Providers have protocol adapters for OpenAI, compatible chat completions, Gemini and Anthropic. The workspace settings accept a model, endpoint, timeout, context size, retry limits, and usage and cost budgets. Hosted inference requires an organization opt-in and an operator-approved target. Exact compatible origins are configured through `AI_APPROVED_ORIGINS`. The private gateway follows fixed routes and disables redirects and proxy discovery.

Keys use the vault's organization-bound AI purpose. The API returns configuration and key presence, while the AI gateway alone can redeem the key. The orchestrator tracks provider-reported tokens and uses conservative reservations before calls. Cost limits use operator-entered prices. Provider discovery and health checks retain status without returning credentials.

The provider connection receives streamed model deltas. The gateway builds a bounded reply, and the worker validates it. The browser receives events and validated results through the scoped investigation stream.

## Evidence and memory

- The registry validates typed inputs and output shapes, executes fixed scoped queries within a statement deadline, and records tool activity. A project-scoped MCP Streamable HTTP endpoint supports tools discovery and invocation with the authenticated platform session. [MCP tools specification](https://modelcontextprotocol.io/specification/2025-11-25/server/tools)
- File checks use a content-verified pinned synthetic checkout and return structural evidence. Logs are categorized at their actual sequence numbers. Scanner, test, policy and artifact tools return bounded allowlisted metadata. The scope also applies to historical execution comparisons and each citation read.
- The model selects short evidence labels, investigation hypotheses, evidence gaps and approved action identifiers. The broker expands those labels to investigation UUIDs, rechecks access to the source records, and validates cited identifiers, versions and files. It renders the summary and confirmed observations from stored facts and renders hypotheses and actions as explicit proposals. Invalid results receive a bounded correction attempt and can finish with insufficient evidence.
- Approved documents and projections of confirmed execution facts are versioned and chunked in project memory. The worker embeds text with local all-MiniLM and indexes 384-dimensional vectors in pgvector. Search combines vector similarity and PostgreSQL keyword ranking within the project. Keyword search remains available during embedding outages. [pgvector](https://github.com/pgvector/pgvector)
- AI hypotheses stay in task results. Confirmed platform facts and human review decisions have separate collection types. Document deletion and expiration invalidate memory citations. A Phase 5 review decision records the human's disposition and leaves all security findings, policies, and source records under their existing workflows.

## Local verification

```bash
./infra/scripts/setup-dev.sh
docker compose up --build --wait
docker compose --profile local-ai up -d ollama
docker compose --profile local-ai exec -T ollama ollama pull qwen2.5:1.5b
docker compose --profile local-ai exec -T ollama ollama pull all-minilm
./infra/scripts/run-fixture-worker.sh
```

With the fixture worker running, enable and test Ollama under **Workspace settings → AI provider settings**. Start an investigation from an execution, Security Center finding, or AI Agents. The private verification script creates a fresh workspace and produces real build, test and security evidence for its investigations.

```bash
python3 examples/phase5/verify_ai.py --destination /tmp/devsecops-ai-evidence
```

## Phase 6 remediation

The remediation agent consumes completed, validated investigations, recorded failure or scanner observations, and pinned synthetic source. Ollama proposes a single replacement line within the authorized file. The platform constructs the unified diff from the pinned bytes and checks the result independently. A capability is issued only through backend approval. The model receives source evidence and an output schema. The gateway and MCP transport have no access to writer credentials.

The scoped `remediation_status` MCP tool returns approval, static validation and independent verification status. Human reviewers initiate source writes through the application. The memory collection `verified_outcomes` is populated from the validation result after the original issue and regression checks pass. An approved patch, a rejected proposal and a failed attempt remain distinct ledger states.

The covered fixtures, trust boundaries, operating commands and carryover gates are listed in the [Phase 6 report](docs/phase6-remediation.md).
