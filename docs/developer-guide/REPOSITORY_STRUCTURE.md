# Repository Structure Guide

Complete top-down map of the **DevSecOps Project** codebase as observed in commit `96bd9fe`.

```text
DevSecOps-Project/
├── .github/workflows/
│   └── deploy-ec2.yml                 # Push/dispatch CI (lint/test/build/ruff) + EC2 SSH deploy
├── .env.example                       # Environment template (secrets populated by setup-dev scripts)
├── compose.yaml                       # 10 runtime containers + migrate + optional profiles
├── alembic.ini & pyproject.toml       # Migration runner & Ruff/Pytest settings
├── devsecops-cli & devsecops-cli.ps1  # Cross-platform CLI/TUI launcher wrappers
│
├── apps/web/                          # React 19 + TypeScript + Vite 7 + Tailwind 4 SPA
│   ├── Dockerfile                     # Node 22 build -> Nginx 1.28-alpine runtime
│   ├── package.json & tsconfig.json
│   ├── src/
│   │   ├── App.tsx, shell.tsx, api.ts, pages.tsx, settings.tsx, setup-gate.tsx
│   │   ├── repositories/              # Provider picker, onboarding wizard, env variables
│   │   ├── pipelines/                 # React Flow builder, Monaco YAML editor, execution UI
│   │   ├── scanning/                  # Security Center & findings triage
│   │   ├── agents/                    # Agents dashboard, AI settings, MCP assistant, RAG memory
│   │   ├── remediation/               # Monaco diff, Approval Center, before/after comparison
│   │   ├── delivery/                  # Releases, Deployments, Environments
│   │   └── terminal/                  # Browser Web Terminal (/terminal)
│   └── tests/                         # Playwright E2E specs (7 .spec.ts files)
│
├── services/
│   ├── api/
│   │   ├── Dockerfile                 # Multi-target Python 3.12 + actionlint 1.7.12 image
│   │   ├── requirements*.txt          # Runtime & test Python dependencies
│   │   ├── devsecops/
│   │   │   ├── main.py, config.py, models.py, schemas.py, security.py, workspaces.py, db.py, errors.py
│   │   │   ├── routes/                # Auth & Organizations REST endpoints
│   │   │   ├── repositories/          # Connections, Vault, Source, Detection v2, Variables, Webhooks
│   │   │   ├── pipelines/             # DAG graph, Export, GitHub API/Workflow/Reconcile, OIDC, Broker
│   │   │   ├── scanning/              # Catalog, Parsers, Ingest, Policy, Security Center API
│   │   │   ├── agents/                # Catalog, Providers, Gateway, Orchestrator, MCP, Memory, Worker
│   │   │   ├── remediation/           # Proposals, Governance, Providers, Writer, Verification
│   │   │   ├── releases/ & deployments/
│   │   │   └── cli/                   # Interactive TUI/CLI package
│   │   └── tests/                     # Pytest suites (test_foundation, test_phase2..6, test_github_byo)
│   ├── delivery/worker.py             # Standalone delivery worker daemon
│   └── worker/                        # Pinned scanner runner, ZAP passive driver, Dockerfile.scanners
│
├── migrations/versions/               # 15 Alembic revisions (20261210_01 .. 20261210_15)
├── infra/                             # Nginx configs/certs, Postgres runtime role init, sh/ps1 scripts
├── examples/                          # Synthetic Go/Node/Python/multi/remediation/security catalogs
├── packages/                          # Shared client packages if applicable
└── docs/                              # Full documentation ecosystem, 30 diagrams, evidence & screenshots
```

