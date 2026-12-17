# AI Agent Architecture

**DevSecOps Project** implements a **Level 2 semi-autonomous multi-agent architecture** spanning read-only failure/security investigation (`services/api/devsecops/agents/`) and governed remediation patch synthesis (`services/api/devsecops/remediation/`).

## Design Guarantees

1. **Bounded Evidence Only (`readOnlyHint: True`):** Investigation agents never touch the network, host shell, raw Git working trees, or unredacted environment variables. They read strictly from 17 registered **Model Context Protocol (MCP)** tools (`evidence.py`) constrained by `3`-second PostgreSQL statement timeouts and automatic credential regex scrubbing (`redact()`).
2. **Observation vs. Hypothesis Separation:** Every investigation output conforms to strict JSON Schema (`contracts.py`). Findings cited as `observations` must carry valid `evidence_id` references pointing to real database records checked by `source_exists()`; speculative deductions are flagged explicitly as `hypotheses`.
3. **Human Governance Barrier:** Even when an AI agent pinpoints a root cause and generates an exact line-level code fix (`proposals.py`), the repository state stays untouched until a qualified human approves the immutable cryptographic digest.
4. **Private Key Brokerage (`ai-gateway`):** Only `ai-gateway` holds `AI_VAULT_TOKEN` and sits on `model-egress`. Neither `api` nor `ai-worker` sees decrypted API keys.

## Agent Roster Overview

| Identifier | Functional Group | Primary Domain |
| --- | --- | --- |
| `planner` | Orchestration & Strategy | Triage coordination, policy blockers, shared historical context |
| `code` | Source Code Analysis | Pinned file inspection, static syntax & build-entry issues |
| `build` | Build Diagnostics | Compiler/bundler failures, run comparisons, container builds |
| `test` | Test Intelligence | Failed unit/integration counts, assertion failures, test regressions |
| `security` | AppSec & Compliance | CVEs, CWEs, SAST/SCA/secret reports, CycloneDX/SPDX SBOMs |
| `release` | Release Governance | Artifact checksums, policy gates, incomplete report verification |
| `deployment` | Rollout & Health | Delivery target state, rollout failures, HTTP probe diagnostics |
| `incident-response` | Operational Triage | Execution timelines, run-over-run regressions, incident memory |
| `remediation` *(service/override)* | Patch Synthesis | Evidence-grounded unified diffs validated against pinned repo trees |

