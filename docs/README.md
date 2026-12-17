# DevSecOps Project — Documentation Portal

Welcome to the documentation system for **DevSecOps Project**, organized by audience, lifecycle stage, and technical domain. Every document reflects the observed source code, Alembic schema revisions (`20261210_01` through `20261210_15`), Docker Compose topology, and verification artifacts in the repository.

- **Single-File Handbook:** [COMPLETE_PROJECT_HANDBOOK.md](COMPLETE_PROJECT_HANDBOOK.md)
- **30-Diagram Visual Library:** [diagrams/ARCHITECTURE_DIAGRAMS.md](diagrams/ARCHITECTURE_DIAGRAMS.md)
- **Documentation Validation Report:** [DOCUMENTATION_VALIDATION_REPORT.md](DOCUMENTATION_VALIDATION_REPORT.md)

---

## 1. Platform Overview & Strategy

| Document | Scope |
| --- | --- |
| [PROJECT_OVERVIEW.md](PROJECT_OVERVIEW.md) | Vision, control-plane vs execution-plane architecture, and closed-loop lifecycle |
| [PROBLEM_STATEMENT.md](PROBLEM_STATEMENT.md) | Operational, security, and investigative problems solved by the platform |
| [CORE_CAPABILITIES.md](CORE_CAPABILITIES.md) | Capability inventory mapped to code modules and implementation status |
| [TECHNOLOGY_STACK.md](TECHNOLOGY_STACK.md) | Verified component versions, rationales, and engineering tradeoffs |
| [BENEFITS_AND_USE_CASES.md](BENEFITS_AND_USE_CASES.md) | Value analysis for solo developers, teams, DevSecOps engineers, and researchers |
| [COMPETITIVE_POSITIONING.md](COMPETITIVE_POSITIONING.md) | Technical comparison with GitHub Actions, GitLab CI/CD, Jenkins, Copilot Autofix, Snyk, and SonarQube |
| [IMPLEMENTATION_STATUS.md](IMPLEMENTATION_STATUS.md) | Evidence-backed feature classification across all modules and gates |
| [LIMITATIONS.md](LIMITATIONS.md) | Known architectural bounds, Windows/sandbox constraints, and incomplete integrations |
| [ROADMAP.md](ROADMAP.md) | Phase history (1–7), BYO GitHub Actions migration, and planned enhancements |
| [GLOSSARY.md](GLOSSARY.md) | Canonical definitions for control plane, leases, provenance, MCP, RAG, and gates |
| [FAQ.md](FAQ.md) | Frequently asked installation, GitHub App, AI provider, TLS, and remediation questions |

---

## 2. Getting Started

| Document | Scope |
| --- | --- |
| [getting-started/QUICK_START.md](getting-started/QUICK_START.md) | Zero-to-running setup using Docker Compose and setup scripts |
| [getting-started/INSTALLATION.md](getting-started/INSTALLATION.md) | Linux, macOS, Windows (WSL 2 + Docker Desktop), and prerequisite matrix |
| [getting-started/ENVIRONMENT_SETUP.md](getting-started/ENVIRONMENT_SETUP.md) | Full `.env.example` and runtime environment variable reference |
| [getting-started/FIRST_PROJECT.md](getting-started/FIRST_PROJECT.md) | Guided walkthrough importing and analyzing a Go/Node/Python repo |
| [getting-started/TROUBLESHOOTING.md](getting-started/TROUBLESHOOTING.md) | Resolving Docker pipe errors, Alembic state, TLS, CSP, and AI/GitHub issues |

---

## 3. User & Operator Guide

| Document | Scope |
| --- | --- |
| [user-guide/USER_WORKFLOW.md](user-guide/USER_WORKFLOW.md) | Complete 20-step lifecycle from account signup to deployment |
| [user-guide/WORKSPACE_MANAGEMENT.md](user-guide/WORKSPACE_MANAGEMENT.md) | Multi-tenant organizations, invitations, RBAC roles, and setup gates |
| [user-guide/CONNECTED_ACCOUNTS.md](user-guide/CONNECTED_ACCOUNTS.md) | Connecting GitHub, GitLab, and BYO AI providers safely |
| [user-guide/REPOSITORY_IMPORT.md](user-guide/REPOSITORY_IMPORT.md) | Repository search, branch selection, and snapshot limits |
| [user-guide/PROJECT_ONBOARDING.md](user-guide/PROJECT_ONBOARDING.md) | Four-step onboarding wizard and automated detector v2.0.0 |
| [user-guide/ENVIRONMENT_VARIABLES.md](user-guide/ENVIRONMENT_VARIABLES.md) | Masked write-only secrets, `.env` batch import, and variable versioning |
| [user-guide/PIPELINE_BUILDER.md](user-guide/PIPELINE_BUILDER.md) | React Flow visual DAG editor, stage library, and Monaco YAML inspector |
| [user-guide/PIPELINE_EXECUTION.md](user-guide/PIPELINE_EXECUTION.md) | GitHub Actions dispatch (PR vs direct push), local fixture runs, cancellations |
| [user-guide/EXECUTION_MONITORING.md](user-guide/EXECUTION_MONITORING.md) | Stage failure report card, `xterm.js` streaming logs, job log backfill |
| [user-guide/SECURITY_CENTER.md](user-guide/SECURITY_CENTER.md) | Unified finding triage, severity filtering, redaction, and SBOM downloads |
| [user-guide/AI_INVESTIGATION.md](user-guide/AI_INVESTIGATION.md) | Multi-agent root cause analysis, agent selection, and streaming assistant |
| [user-guide/REMEDIATION.md](user-guide/REMEDIATION.md) | Generating diffs, validation checks, isolated PR sync, and re-verification |
| [user-guide/APPROVALS.md](user-guide/APPROVALS.md) | Approval Center, cryptographic digests, dual/sole-manager governance |
| [user-guide/DEPLOYMENT.md](user-guide/DEPLOYMENT.md) | Release readiness gates, OIDC deployment targets, and rollbacks |
| [user-guide/TERMINAL_CONTROL_PLANE.md](user-guide/TERMINAL_CONTROL_PLANE.md) | Interactive CLI/TUI (`devsecops-cli`) and Web Terminal (`/terminal`) |

---

## 4. Architecture & Internals

| Document | Scope |
| --- | --- |
| [architecture/SYSTEM_ARCHITECTURE.md](architecture/SYSTEM_ARCHITECTURE.md) | Four-level C4 model (System Context, Containers, Components, Internals) |
| [architecture/FRONTEND_ARCHITECTURE.md](architecture/FRONTEND_ARCHITECTURE.md) | React 19 SPA modules, React Query, React Flow, Monaco, and theme tokens |
| [architecture/BACKEND_ARCHITECTURE.md](architecture/BACKEND_ARCHITECTURE.md) | FastAPI app structure, background workers, vault, source, and gateway services |
| [architecture/DATABASE_ARCHITECTURE.md](architecture/DATABASE_ARCHITECTURE.md) | Complete PostgreSQL 18 + pgvector schema across 50+ tables and 15 migrations |
| [architecture/CONTROL_EXECUTION_PLANES.md](architecture/CONTROL_EXECUTION_PLANES.md) | Separation of governance APIs from external GitHub Actions & local sandboxes |
| [architecture/EVENT_DRIVEN_ARCHITECTURE.md](architecture/EVENT_DRIVEN_ARCHITECTURE.md) | DB task queues, Redis Pub/Sub wakeups, SSE cursors, and webhooks |
| [architecture/MULTI_TENANCY.md](architecture/MULTI_TENANCY.md) | Organization/project scoping, forced PostgreSQL RLS, and RBAC matrix |
| [architecture/DATA_FLOW.md](architecture/DATA_FLOW.md) | End-to-end telemetry, credential, artifact, and finding data flows |
| [architecture/TRUST_BOUNDARIES.md](architecture/TRUST_BOUNDARIES.md) | Compose network segmentation, internal tokens, and SSRF protections |
| [architecture/DESIGN_DECISIONS.md](architecture/DESIGN_DECISIONS.md) | Key architectural tradeoffs (PostgreSQL RLS vs separate DBs, GitHub Actions BYO, etc.) |

---

## 5. AI, Pipelines, Integrations, Deployment, Developer & Governance

- **AI Subsystem:** [ai/AGENT_ARCHITECTURE.md](ai/AGENT_ARCHITECTURE.md) · [ai/AGENT_RESPONSIBILITIES.md](ai/AGENT_RESPONSIBILITIES.md) · [ai/AGENT_ORCHESTRATION.md](ai/AGENT_ORCHESTRATION.md) · [ai/AI_PROVIDERS.md](ai/AI_PROVIDERS.md) · [ai/LOCAL_AI_SETUP.md](ai/LOCAL_AI_SETUP.md) · [ai/HOSTED_AI_SETUP.md](ai/HOSTED_AI_SETUP.md) · [ai/MCP_ARCHITECTURE.md](ai/MCP_ARCHITECTURE.md) · [ai/RAG_ARCHITECTURE.md](ai/RAG_ARCHITECTURE.md) · [ai/AGENT_MEMORY.md](ai/AGENT_MEMORY.md) · [ai/ROOT_CAUSE_ANALYSIS.md](ai/ROOT_CAUSE_ANALYSIS.md) · [ai/INTELLIGENT_REMEDIATION.md](ai/INTELLIGENT_REMEDIATION.md) · [ai/HUMAN_IN_THE_LOOP.md](ai/HUMAN_IN_THE_LOOP.md)
- **Pipelines & Scanners:** [pipelines/PIPELINE_LIFECYCLE.md](pipelines/PIPELINE_LIFECYCLE.md) · [pipelines/PIPELINE_GENERATION.md](pipelines/PIPELINE_GENERATION.md) · [pipelines/PIPELINE_GRAPH_MODEL.md](pipelines/PIPELINE_GRAPH_MODEL.md) · [pipelines/PIPELINE_STAGES.md](pipelines/PIPELINE_STAGES.md) · [pipelines/GITHUB_ACTIONS.md](pipelines/GITHUB_ACTIONS.md) · [pipelines/GITLAB_CI.md](pipelines/GITLAB_CI.md) · [pipelines/WORKFLOW_SYNCHRONIZATION.md](pipelines/WORKFLOW_SYNCHRONIZATION.md) · [pipelines/SECURITY_SCANNERS.md](pipelines/SECURITY_SCANNERS.md) · [pipelines/POLICY_GATES.md](pipelines/POLICY_GATES.md) · [pipelines/ARTIFACT_MANAGEMENT.md](pipelines/ARTIFACT_MANAGEMENT.md)
- **Integrations:** [integrations/GITHUB_APP_SETUP.md](integrations/GITHUB_APP_SETUP.md) · [integrations/GITLAB_SETUP.md](integrations/GITLAB_SETUP.md) · [integrations/OAUTH.md](integrations/OAUTH.md) · [integrations/WEBHOOKS.md](integrations/WEBHOOKS.md) · [integrations/TOKEN_MANAGEMENT.md](integrations/TOKEN_MANAGEMENT.md) · [integrations/PROVIDER_PERMISSIONS.md](integrations/PROVIDER_PERMISSIONS.md)
- **Deployment & Ops:** [deployment/LOCAL_DEPLOYMENT.md](deployment/LOCAL_DEPLOYMENT.md) · [deployment/AWS_DEPLOYMENT.md](deployment/AWS_DEPLOYMENT.md) · [deployment/DOCKER_DEPLOYMENT.md](deployment/DOCKER_DEPLOYMENT.md) · [deployment/KUBERNETES_DEPLOYMENT.md](deployment/KUBERNETES_DEPLOYMENT.md) · [deployment/HTTPS_CONFIGURATION.md](deployment/HTTPS_CONFIGURATION.md) · [deployment/PRODUCTION_CHECKLIST.md](deployment/PRODUCTION_CHECKLIST.md) · [deployment/BACKUP_AND_RESTORE.md](deployment/BACKUP_AND_RESTORE.md) · [deployment/SCALING.md](deployment/SCALING.md) · [deployment/OPERATIONS_RUNBOOK.md](deployment/OPERATIONS_RUNBOOK.md)
- **Developer Guide:** [developer-guide/REPOSITORY_STRUCTURE.md](developer-guide/REPOSITORY_STRUCTURE.md) · [developer-guide/DEVELOPMENT_SETUP.md](developer-guide/DEVELOPMENT_SETUP.md) · [developer-guide/FRONTEND_DEVELOPMENT.md](developer-guide/FRONTEND_DEVELOPMENT.md) · [developer-guide/BACKEND_DEVELOPMENT.md](developer-guide/BACKEND_DEVELOPMENT.md) · [developer-guide/DATABASE_MIGRATIONS.md](developer-guide/DATABASE_MIGRATIONS.md) · [developer-guide/API_REFERENCE.md](developer-guide/API_REFERENCE.md) · [developer-guide/TESTING_GUIDE.md](developer-guide/TESTING_GUIDE.md) · [developer-guide/ADDING_AI_AGENTS.md](developer-guide/ADDING_AI_AGENTS.md) · [developer-guide/ADDING_AI_PROVIDERS.md](developer-guide/ADDING_AI_PROVIDERS.md) · [developer-guide/ADDING_SCANNERS.md](developer-guide/ADDING_SCANNERS.md) · [developer-guide/DEBUGGING.md](developer-guide/DEBUGGING.md)
- **Security & Governance:** [governance/SECURITY_ARCHITECTURE.md](governance/SECURITY_ARCHITECTURE.md) · [governance/AUTHENTICATION.md](governance/AUTHENTICATION.md) · [governance/AUTHORIZATION.md](governance/AUTHORIZATION.md) · [governance/SECRETS_MANAGEMENT.md](governance/SECRETS_MANAGEMENT.md) · [governance/THREAT_MODEL.md](governance/THREAT_MODEL.md) · [governance/AUDIT_LOGGING.md](governance/AUDIT_LOGGING.md) · [governance/DATA_PRIVACY.md](governance/DATA_PRIVACY.md)
- **Language & Workflow Examples:** [examples/GO_PROJECT.md](examples/GO_PROJECT.md) · [examples/NODE_PROJECT.md](examples/NODE_PROJECT.md) · [examples/PYTHON_PROJECT.md](examples/PYTHON_PROJECT.md) · [examples/JAVA_PROJECT.md](examples/JAVA_PROJECT.md) · [examples/MULTI_SERVICE_PROJECT.md](examples/MULTI_SERVICE_PROJECT.md) · [examples/REMEDIATION_EXAMPLE.md](examples/REMEDIATION_EXAMPLE.md)
- **Historical Phase Reports & Evidence:** [phase6-remediation.md](phase6-remediation.md) · [github-actions-byo-migration.md](github-actions-byo-migration.md) · [github-actions-byo-report.md](github-actions-byo-report.md) · [generated-workflow-sample.yml](generated-workflow-sample.yml) · [evidence/](evidence/) · [screenshots/](screenshots/)

