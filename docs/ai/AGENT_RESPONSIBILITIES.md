# Agent Responsibilities, Inputs, Outputs & Collaboration

Each specialized agent defined in [services/api/devsecops/agents/contracts.py](../../services/api/devsecops/agents/contracts.py) and [evidence.py](../../services/api/devsecops/agents/evidence.py) has an isolated, non-overlapping tool slice (`AGENT_TOOLS`).

## Agent-by-Agent Matrix

| Agent | Authorized Read-Only MCP Tools (`AGENT_TOOLS`) | Primary Inputs | Structured Outputs |
| --- | --- | --- | --- |
| **Planner Agent (`planner`)** | `project_metadata`, `policy_evaluation`, `search_memory`, `approved_documentation` | Run failure trigger, user question, workspace policy | Triage plan, delegated sub-agent sequence, known advisory match |
| **Code Agent (`code`)** | `pinned_repository_file`, `project_metadata`, `build_results`, `pipeline_logs`, `approved_documentation` | Failing stage, file path hints, commit SHA | Pinpointed source lines causing syntax, import, or config breakage |
| **Build Agent (`build`)** | `pipeline_logs`, `build_results`, `project_metadata`, `compare_executions`, `pinned_repository_file` | Build exit code, compiler/bundler log excerpt, prior run | Root cause of dependency resolution, Dockerfile, or toolchain break |
| **Test Agent (`test`)** | `test_reports`, `pipeline_logs`, `compare_executions`, `pinned_repository_file` | Failed assertion counts, stack trace excerpts, historical pass runs | Regression vs. pre-existing test analysis & failing assertion root cause |
| **Security Agent (`security`)** | `security_findings`, `scanner_reports`, `sbom_components`, `pinned_repository_file`, `approved_documentation` | CVE/CWE alerts, SBOM packages, scanner provenance, coverage status | Vulnerability exploitability summary, fixed version recommendation |
| **Release Agent (`release`)** | `release_readiness`, `policy_evaluation`, `release_artifacts`, `sbom_components`, `scanner_reports` | Release ID / Run ID provenance & policy blockers | Exact gate blockers preventing package/release promotion |
| **Deployment Agent (`deployment`)** | `deployment_evidence`, `policy_evaluation`, `project_metadata`, `release_artifacts`, `approved_documentation` | Deployment ID, target environment, failed service health checks | Health probe diagnosis, rollback readiness assessment |
| **Incident Response Agent (`incident-response`)** | `execution_events`, `compare_executions`, `search_memory`, `pipeline_logs` | Multi-stage failure spike, blocked run, anomalous event sequence | Timeline correlation & cross-run pattern match against `ai_documents` |
| **Remediation Service (`remediation`)** | Bounded candidate files (`_github_target_candidates` / fixture tar) + finding/stage context | Failing stage error or finding + pinned SHA + `remediation` model override | Deterministic unified diff, validation check report, risk assessment |

## Collaboration Rules

- **Scoped Routing:** Triggered investigations select primary/supporting specialists automatically based on event type (`build_failed` -> `build`/`code`; `test_failed` -> `test`/`code`; `critical_finding` -> `security`; `gate_blocked` -> `release`/`deployment`; `manual`/`assistant` -> `planner` + domain specialists).
- **Stage-Specific Launch:** From the UI **Stage Failure Analysis** card, clicking **Launch Agent (`<stage>`)** scopes the investigation directly to the failing stage and run context.
- **Safety Limitations:** Agents cannot write files directly, trigger network curls, approve proposals, or view plaintext secrets.

