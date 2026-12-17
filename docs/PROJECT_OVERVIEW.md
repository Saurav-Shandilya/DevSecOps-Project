# Project Overview

**DevSecOps Project** is an Agentic AI-powered DevSecOps control plane built to unify repository onboarding, declarative CI/CD pipeline generation, visual DAG authoring, native GitHub Actions execution, multi-scanner security normalization, AI root cause investigation, human-governed remediation, and post-fix verification inside one multi-tenant workspace.

## Core Design Philosophy

1. **Control Plane vs. Execution Plane Separation:** DevSecOps Project never tries to displace mature compute planes like GitHub Actions. Instead, it acts as the persistent governance, security, intelligence, and policy layer that compiles workflows, synchronizes variables, tracks logs/artifacts, normalizes findings, and verifies patches against remote execution truth.
2. **Closed-Loop Accountability:** Unlike fire-and-forget AI coding assistants, every AI observation must cite an immutable evidence record retrieved from read-only Model Context Protocol (MCP) tools, and every code/configuration patch must pass human approval plus an independent verification rerun before a finding or stage failure is marked resolved.
3. **Zero-Trust Credential Isolation:** Secrets never touch browser storage, public API responses, prompt text, execution logs, or generic application worker containers. Dedicated `vault`, `source`, and `ai-gateway` microservices isolate decryption and outbound calls along distinct internal Docker networks.

## Closed-Loop Intelligence Lifecycle

```text
1. Detect     ──▶ Bounded repository analysis + 10 containerized scanners + CI job telemetry
2. Analyze    ──▶ 8 specialized AI agents query 17 read-only MCP evidence tools + pgvector RAG
3. Plan       ──▶ Deterministic DAG pipeline builder + workspace policy thresholds
4. Remediate  ──▶ Unified diff generation + repository base-SHA validation + Human Approval Center
5. Verify     ──▶ Isolated branch / PR commit + independent pipeline rerun + coverage comparison
6. Learn      ──▶ Approved & verified outcomes indexed into scoped PostgreSQL pgvector memory
```

## Platform Surfaces

- **Web Workspace (`apps/web`):** React 19 + TypeScript UI featuring React Flow DAG editing, Monaco YAML/diff previews, live `xterm.js`-style execution log viewers, Security Center, AI Agents dashboard, Approval Center, and an embedded Web Terminal.
- **Terminal Control Plane (`services/api/devsecops/cli/` & `/workspaces/:id/terminal`):** Full platform lifecycle management from a keyboard-driven terminal TUI or command prompt.
- **FastAPI Control Plane (`services/api`):** Versioned `/api/v1` REST API, SSE real-time streams, webhook ingress, internal service brokers (`vault`, `source`, `remediation-writer`, `executor`, `ai-gateway`), and background reconcilers/workers.

