# Complete Architecture Diagram Library (30 Diagrams)

All 30 system, security, pipeline, AI, database, and deployment diagrams for **DevSecOps Project**, authored strictly in GitHub-compatible Mermaid syntax grounded in actual implementation code.

---

## 1. High-Level System Architecture

```mermaid
flowchart LR
    User["Developer or Admin"] --> Proxy["Nginx TLS Edge :8443"]
    Proxy --> SPA["React 19 Web UI"]
    Proxy --> API["FastAPI Control Plane"]
    API --> PG["PostgreSQL 18 + pgvector"]
    API --> Redis["Redis 7.4"]
    API --> Vault["Vault Service"]
    API --> Source["Source Broker"]
    API --> Worker["AI Worker + Gateway"]
    Source --> GitHub["GitHub API and Actions"]
    Source --> GitLab["GitLab API"]
    Worker --> LLM["BYO AI Providers"]
```

## 2. Complete Technical Architecture

```mermaid
flowchart TB
    Browser["Web Browser or devsecops-cli"] -->|HTTPS :8443| Edge["web Nginx 1.28-alpine"]
    Edge --> SPA["Static React 19 + Monaco + React Flow"]
    Edge --> API["api FastAPI Control Plane"]

    subgraph ServicesNet["Internal services Network"]
        API --> Vault["vault AES-256-GCM Keys"]
        API --> Source["source Git and Tarball Broker"]
        API --> Writer["remediation-writer Bare Git"]
        API --> Executor["executor Worker Broker"]
        AIWorker["ai-worker Async Queue"] --> Gateway["ai-gateway Model Proxy"]
        Gateway --> Vault
        Source --> Vault
        Executor --> Vault
        Executor --> Source
    end

    subgraph DataNet["Internal data Network"]
        PG["postgres pgvector 0.8.2 + RLS"]
        Redis["redis Pub/Sub and Rate Limits"]
    end

    API --> PG
    API --> Redis
    Executor --> PG
    AIWorker --> PG
    AIWorker --> Redis
    Source -->|source-egress| GitHub["GitHub and GitLab"]
    Gateway -->|model-egress| Providers["OpenRouter OpenAI Gemini Anthropic Ollama"]
```

## 3. User Workflow (20-Step End-to-End Flow)

```mermaid
flowchart LR
    S1["1. Register and Login"] --> S2["2. Create Workspace"]
    S2 --> S3["3. Connect GitHub or GitLab"]
    S3 --> S4["4. Connect AI Provider"]
    S4 --> S5["5. Select Repo and Branch"]
    S5 --> S6["6. Auto-Detect Stack"]
    S6 --> S7["7. Env Vars and Secrets"]
    S7 --> S8["8. Visual Pipeline DAG"]
    S8 --> S9["9. Customize and actionlint"]
    S9 --> S10["10. PR or Direct Push Launch"]
    S10 --> S11["11. GitHub Actions Execution"]
    S11 --> S12["12. Live Monitoring and Logs"]
    S12 --> S13["13. Security Center Findings"]
    S13 --> S14["14. Multi-Agent AI Triage"]
    S14 --> S15["15. Remediation Diff Proposal"]
    S15 --> S16["16. Human Approval Center"]
    S16 --> S17["17. Isolated Branch and Verify Run"]
    S17 --> S18["18. Release and Deploy OIDC"]
```

## 4. Four-Step Project Onboarding

```mermaid
flowchart LR
    Step1["Step 1: Select Repository\n(Provider, Repo, Branch, Root)"] --> Step2["Step 2: Configure Project\n(Detector v2.0.0 + Build/Test + Masked Vars)"]
    Step2 --> Step3["Step 3: Generate Pipeline\n(React Flow DAG + Stage Library + YAML)"]
    Step3 --> Step4["Step 4: Review and Launch\n(Diff Preview + Direct Push or Pull Request)"]
```

## 5. Repository Connection Flow

```mermaid
sequenceDiagram
    participant U as User Browser
    participant A as API Control Plane
    participant V as Vault Service
    participant S as Source Service
    participant G as GitHub or GitLab

    U->>A: POST /connections (SecretStr token)
    A->>V: POST /v1/seal (purpose=integration, org, id)
    V-->>A: Encrypted Envelope
    A->>A: Store Connection in Postgres (no plaintext)
    U->>A: POST /connections/{id}/verify
    A->>S: POST /v1/repository (envelope)
    S->>V: POST /v1/source-credential (SOURCE_VAULT_TOKEN)
    V-->>S: Decrypted Credential
    S->>G: Validate Repo Metadata API
    G-->>S: Installation or Token Status
    S-->>A: Verified Metadata (token_hint only)
```

## 6. GitHub App Authorization

```mermaid
sequenceDiagram
    participant Admin as Workspace Admin
    participant Source as Source Service
    participant Vault as Vault Service
    participant GH as GitHub API

    Admin->>Source: App ID + Installation ID + PEM Key
    Note over Source,Vault: Stored sealed in Postgres via /v1/seal
    Source->>Vault: Redeem PEM Private Key
    Source->>Source: Sign Short-Lived RS256 App JWT
    Source->>GH: POST /app/installations/{id}/access_tokens
    GH-->>Source: Scoped Ephemeral Installation Token
    Source->>GH: Authorized Repo, Workflow & PR Operations
```

## 7. GitLab Authorization

```mermaid
sequenceDiagram
    participant Admin as Workspace Admin
    participant API as FastAPI Control Plane
    participant Vault as Vault Service
    participant Source as Source Service
    participant GL as GitLab API

    Admin->>API: Submit GitLab URL and Token (api, read_repository)
    API->>Vault: AES-256-GCM Seal under integration scope
    Vault-->>API: Sealed Envelope
    API->>Source: Verify GitLab Token
    Source->>GL: GET /api/v4/projects
    GL-->>Source: Project List and Permissions
    Source-->>API: Masked Connection Status
```

## 8. Pipeline Generation Flow

```mermaid
flowchart TB
    RepoArchive["In-Memory Bounded Repo Tarball\n(24 MiB / 8000 files max)"] --> Detector["Detector v2.0.0"]
    Detector --> Report["DetectionReport\n(Languages, Dockerfiles, Compose, Env Refs)"]
    Report --> Catalog["Scanner Selection Catalog"]
    Catalog --> Graph["Canonical DAG Compiler\n(topological check + unique stages)"]
    Graph --> GitHubCompiler["GitHub Actions Compiler"]
    GitHubCompiler --> Lint["actionlint 1.7.12 Static Check"]
    Lint --> Revision["github_workflow_revisions + pipeline_versions"]
```

## 9. Canonical Pipeline DAG Structure (8 Phases)

```mermaid
flowchart LR
    P1["Phase 1: Init\nResolve Pinned Source"] --> P2["Phase 2: Build\nCompile and Containerize"]
    P2 --> P3["Phase 3: Test\nUnit and Integration"]
    P1 --> P4A["Phase 4: Gitleaks"]
    P2 --> P4B["Phase 4: Semgrep / Bandit / Gosec"]
    P2 --> P4C["Phase 4: Trivy / Grype FS"]
    P2 --> P5A["Phase 5: Hadolint"]
    P2 --> P5B["Phase 5: Trivy / Grype Image"]
    P5B --> P6["Phase 6: OWASP ZAP Passive"]
    P3 --> P7["Phase 7: Syft SBOM & Collect"]
    P4A --> P7
    P4B --> P7
    P4C --> P7
    P5A --> P7
    P6 --> P7
    P7 --> P8["Phase 8: Deploy\nOIDC & Approval Gate"]
```

## 10. GitHub Actions Execution Flow

```mermaid
sequenceDiagram
    participant UI as Web UI or CLI
    participant API as FastAPI Control Plane
    participant Source as Source Broker
    participant GHA as GitHub Actions Runner

    UI->>API: Launch Pipeline (direct_push=true)
    API->>Source: Commit .github/workflows/devsecops.yml ([skip ci])
    Source-->>API: Commit SHA
    API->>Source: Trigger workflow_dispatch (execution_id)
    Source->>GHA: Start Workflow Run on ubuntu-24.04 or self-hosted
    GHA-->>API: Webhooks (workflow_run / workflow_job)
    API->>Source: Backfill Job Console Logs and Download Artifact ZIPs
    API-->>UI: Live SSE Events, Stage Cards, Findings & Test Counts
```

## 11. Workflow Synchronization Strategies

```mermaid
flowchart TD
    Prepare["POST /workflows\nGenerate YAML + Digest + Check base_blob"] --> Choice{"Launch Mode"}
    Choice -->|Pull Request| Branch["Create devsecops-workflow Branch\nCommit with [skip ci] + Open PR"]
    Choice -->|Direct Push| Push["Push YAML Directly to Target Branch\nwith [skip ci]"]
    Push --> Dispatch["Trigger workflow_dispatch\nLink github_executions Record"]
    Branch --> Review["Team Reviews Diff on GitHub"]
```

## 12. Webhook and SSE Event Flow

```mermaid
flowchart LR
    GitHub["GitHub Webhook Event"] -->|X-Hub-Signature-256| Ingress["POST /webhooks/github"]
    Ingress --> VaultVerify["vault /v1/verify-webhook"]
    VaultVerify --> Dedup["Deduplicate in github_app_deliveries"]
    Dedup --> Reconcile["Update stage_runs & execution_logs"]
    Reconcile --> Pub["Publish to Redis WAKE_CHANNEL"]
    Pub --> SSE["SSE Stream /executions/{id}/stream\nCursor-Resumable"]
    SSE --> Browser["React UI Graph and Logs"]
```

## 13. Multi-Agent Architecture

```mermaid
flowchart TB
    Trigger["Execution Failure / Finding / Assistant Question"] --> Worker["ai-worker Task Loop"]
    Worker --> Planner["planner Agent"]
    Planner --> Specialists["Domain Agents:\ncode | build | test | security | release | deployment | incident-response"]
    Specialists -->|Read-Only Queries| MCP["17 MCP Tools (3s SQL timeout)"]
    Specialists -->|Structured JSON + Redact| Gateway["ai-gateway"]
    Gateway -->|Model Egress| BYO["Selected BYO AI Model"]
    Specialists --> Citations["ai_evidence + Observations vs Hypotheses"]
```

## 14. Agent Collaboration Sequence

```mermaid
sequenceDiagram
    participant Run as Failed Pipeline Run
    participant W as ai-worker
    participant P as Planner Agent
    participant Spec as Build or Security Agent
    participant MCP as MCP Read-Only Tools
    participant LLM as ai-gateway

    Run->>W: Enqueue ai_tasks (run_failed / manual)
    W->>P: Gather plan using project_metadata & policy_evaluation
    P->>MCP: query approved_documentation & search_memory
    MCP-->>P: Bounded Redacted Chunks
    W->>Spec: Delegate domain diagnostics
    Spec->>MCP: pipeline_logs, test_reports, security_findings
    MCP-->>Spec: Evidence Rows with IDs
    Spec->>LLM: Synthesize Structured Observations + Hypotheses
    LLM-->>W: Validated JSON Result
    W->>W: source_exists() Check & Publish to ai_events
```

## 15. MCP Tool Architecture

```mermaid
flowchart LR
    Client["Agent or Authorized MCP Client"] -->|POST /ai/mcp JSON-RPC 2.0| Auth["Scope & ScopedProject Auth + Context Pin"]
    Auth --> Allowlist{"Tool in AGENT_TOOLS?"}
    Allowlist -->|No| Deny["HTTP 403 ai_tool_denied"]
    Allowlist -->|Yes| Validate["Pydantic Input Validation"]
    Validate --> Timeout["SET LOCAL statement_timeout = 3s"]
    Timeout --> Execute["Read-Only SQL or Bounded File Read (<=20 items)"]
    Execute --> Scrub["redact() Secrets Filter"]
    Scrub --> Output["ToolResult (readOnlyHint: True)"]
```

## 16. RAG Retrieval Architecture

```mermaid
flowchart TB
    Query["Search Query + Project Scope"] --> Embed["Embed Query Vector\n(all-minilm or BYO model)"]
    Query --> FTS["PostgreSQL ts_rank_cd Lexical Score"]
    Embed --> Vec["pgvector Cosine Distance <=>\nMatching embedding_model Space"]
    FTS --> Filter["Forced RLS + expires_at > now()\n+ Optional Documentation Collections Filter"]
    Vec --> Filter
    Filter --> Rank["Combined Hybrid Ranking (Top 5 Chunks)"]
```

## 17. AI Provider Routing

```mermaid
flowchart TD
    Request["Agent Inference Request"] --> Override{"Per-Agent Override Set?"}
    Override -->|Yes| Primary["Use overrides[agent] Provider"]
    Override -->|No| Default["Use Workspace Default Provider"]
    Primary --> Consent{"Local Provider or\nexternal_evidence + allow_external?"}
    Default --> Consent
    Consent -->|Blocked| Deny["Block External Transmission"]
    Consent -->|Allowed| Call["ai-gateway /v1/generate"]
    Call -->|Transient 429/502| Retry{"Retries Left or Fallback?"}
    Retry -->|Yes| Fallback["Route to Fallback Provider"]
    Retry -->|No| Surface["Surface Error Cleanly to UI"]
```

## 18. Failure Investigation Flow

```mermaid
flowchart LR
    Fail["Stage Failed\n(e.g. Build, Test, or ZAP)"] --> Logs["Auto-Ingest GitHub Job Logs\n& Scanner Coverage State"]
    Logs --> Panel["Execution UI:\nStage Failure Analysis & Action Report"]
    Panel -->|Operator Clicks| Launch["Launch Stage-Fix Agent"]
    Launch --> RCA["Cited Observations + Root Cause Report"]
    RCA --> RemBtn["Launch Remediation Patch Generator"]
```

## 19. Human Approval Flow

```mermaid
flowchart TD
    Proposal["Generated Unified Diff Patch"] --> CheckManagers{"Workspace Managers > 1?"}
    CheckManagers -->|Yes| FourEyes["Creator != Approver Required\n(Self-Approval HTTP 403)"]
    CheckManagers -->|No (Solo)| Sole["Sole Manager Approval Permitted"]
    FourEyes --> Digest["Bind Approval to Immutable SHA-256 Digest\n(patch, base_commit, config, policy, expiry)"]
    Sole --> Digest
    Digest --> Decision{"Human Decision"}
    Decision -->|Approve| Ready["Ready for Isolated Branch Apply"]
    Decision -->|Reject| Blocked["Blocked (No Git Write)"]
    Decision -->|Request Revision| Revise["New Patch Revision Needed"]
```

## 20. Remediation Lifecycle

```mermaid
stateDiagram-v2
    [*] --> Drafted: Generate Patch from Evidence
    Drafted --> Validated: Tree Check in remediation-writer / Source
    Validated --> AwaitingApproval: Enter Approval Center
    AwaitingApproval --> Rejected: Human Rejects
    AwaitingApproval --> Approved: SHA-256 Approval Binding Signed
    Approved --> Applied: Commit to remediation-id Branch + PR ([skip ci])
    Applied --> Verifying: Independent Verification Pipeline Runs
    Verifying --> Verified: Tests Pass + Comparable Coverage Preserved
    Verifying --> Unresolved: Checks Still Fail or Coverage Missing
    Verified --> [*]
```

## 21. Independent Verification Flow

```mermaid
sequenceDiagram
    participant App as Approval Decision
    participant Writer as Source / Remediation Writer
    participant CI as GitHub Actions / Worker
    participant Ver as verification.py
    participant Mem as ai_documents (RAG)

    App->>Writer: Verify Approval Digest & Apply Diff
    Writer->>CI: Commit Isolated Branch Commit SHA
    CI->>Ver: Completed Run + Test Results + Scanner Reports
    Ver->>Ver: Check Comparable Scanner Coverage Before vs After
    alt Checks Passed & Coverage Comparable
        Ver->>Mem: Ingest Verified Fix Summary (verified_*)
    else Unresolved or Missing Coverage
        Ver->>Ver: Keep Finding Open / Mark Unresolved
    end
```

## 22. Core Database ER Diagram

```mermaid
erDiagram
    ORGANIZATIONS ||--o{ MEMBERSHIPS : has
    ORGANIZATIONS ||--o{ PROJECTS : owns
    ORGANIZATIONS ||--o{ PROVIDER_CONNECTIONS : stores
    ORGANIZATIONS ||--o{ AI_MODEL_PROVIDERS : catalogs
    PROJECTS ||--o{ REPOSITORY_CONNECTIONS : links
    PROJECTS ||--o{ PIPELINE_VERSIONS : versions
    PROJECTS ||--o{ PIPELINE_RUNS : executes
    PROJECTS ||--o{ SECURITY_FINDINGS : tracks
    PROJECTS ||--o{ AI_INVESTIGATIONS : analyzes
    PROJECTS ||--o{ REMEDIATION_PROPOSALS : remediates
    PIPELINE_RUNS ||--o{ STAGE_RUNS : contains
    PIPELINE_RUNS ||--o{ GITHUB_EXECUTIONS : maps
    PIPELINE_RUNS ||--o{ SECURITY_SCAN_REPORTS : produces
    SECURITY_FINDINGS ||--o{ REMEDIATION_PROPOSALS : triggers
    REMEDIATION_PROPOSALS ||--o{ REMEDIATION_PATCHES : versions
    REMEDIATION_PATCHES ||--o{ REMEDIATION_APPROVALS : gates
```

## 23. Tenant Isolation Architecture

```mermaid
flowchart TB
    Req["HTTP Request to /organizations/{org_id}/..."] --> Dep["FastAPI Scope & ScopedProject"]
    Dep -->|Check membership & org match| Tx["Start SQLAlchemy Transaction"]
    Tx --> GUC["SET LOCAL app.organization_id = org_id"]
    GUC --> Role["app_runtime Non-Owner Role"]
    Role --> RLS["PostgreSQL FORCE ROW LEVEL SECURITY"]
    RLS --> Vault["Vault AAD Check: purpose + org_id + subject_id"]
```

## 24. Secret Management Flow

```mermaid
flowchart LR
    Input["Secret Input (PAT / API Key / Env Var)"] -->|HTTPS SecretStr| API["API Validates & Never Logs"]
    API -->|POST /v1/seal| Vault["Vault Container\n(VAULT_MASTER_KEY)"]
    Vault -->|AES-256-GCM Ciphertext| DB["PostgreSQL Encrypted Column"]
    Source["Source Broker"] -->|SOURCE_VAULT_TOKEN| Vault
    Gateway["AI Gateway"] -->|AI_VAULT_TOKEN| Vault
    Source -->|PyNaCl SealedBox| GitHubSecrets["GitHub Repository Encrypted Secrets"]
```

## 25. AWS Deployment Architecture

```mermaid
flowchart TB
    Internet["HTTPS Client or GitHub Webhooks"] -->|Port 8443| SG["AWS EC2 Security Group\n(22 SSH restricted, 8443 HTTPS)"]
    SG --> EC2["EC2 Ubuntu Instance (t3.medium / t3.large + Swap)"]
    subgraph Host["Docker Compose Stack"]
        Nginx["web Nginx Edge (:8443 TLS)"]
        Control["api + vault + source + ai-* + executor + remediation-writer"]
        Storage["postgres_data + remediation_repositories EBS Volumes"]
    end
    Nginx --> Control
    Control --> Storage
    GHA["GitHub Actions deploy-ec2.yml"] -->|SSH Deploy Key| EC2
```

## 26. Docker Service Architecture

```mermaid
flowchart LR
    Web["web (nginx:1.28-alpine)"] -->|services net| API["api (python:3.12)"]
    Migrate["migrate (alembic head)"] -.->|depends_on service_completed| API
    API -->|data net| PG["postgres (pgvector:0.8.2-pg18)"]
    API -->|data net| Redis["redis (7.4-alpine)"]
    API -->|services net| Vault["vault"]
    API -->|services net| Source["source"]
    API -->|services net| Writer["remediation-writer"]
    API -->|services net| Executor["executor"]
    AIW["ai-worker"] -->|services net| AIG["ai-gateway"]
    AIW -->|data net| PG
```

## 27. Release and Deployment Flow

```mermaid
flowchart LR
    Run["Completed Pipeline Run"] --> Gate["Release Readiness Check\n(Artifacts, Tests, SBOM, Scan Policy)"]
    Gate -->|No Blockers| Release["delivery_releases (ready)"]
    Release --> Target["Select delivery_target + Environment"]
    Target --> Auth["Create delivery_authorizations"]
    Auth --> OIDC["Verify GitHub Actions OIDC JWT\n(aud, sha, ref, environment)"]
    OIDC --> Deploy["Execute & Record Health Probes"]
    Deploy -->|Unhealthy| Rollback["Trigger Rollback Reference"]
```

## 28. Backup and Recovery Flow

```mermaid
flowchart TD
    Cron["Scheduled Snapshot or Manual Run"] --> Dump["pg_dump -Fc devsecops"]
    Cron --> TarGit["tar devsecops_remediation_repositories"]
    Cron --> VaultKey["Secure KMS Backup of VAULT_MASTER_KEY"]
    Dump --> Store["Encrypted Off-Host Storage"]
    TarGit --> Store
    VaultKey --> Store
    Store -->|Disaster Recovery| Restore["pg_restore + Volume Mount + alembic upgrade head"]
```

## 29. Trust Boundaries Matrix

```mermaid
flowchart TB
    subgraph ZoneEdge["Zone 1: Public Edge"]
        Nginx["Nginx Reverse Proxy"]
    end
    subgraph ZoneCore["Zone 2: Trusted Internal Control"]
        API["FastAPI Control Plane"]
        Vault["Secret Vault (No DB)"]
        Writer["Remediation Writer (No Internet)"]
    end
    subgraph ZoneData["Zone 3: Internal State"]
        PG["Postgres Forced RLS"]
        Redis["Redis Cache"]
    end
    subgraph ZoneEgress["Zone 4: Controlled Egress"]
        Source["Source Broker (GitHub/GitLab only)"]
        Gateway["AI Gateway (SSRF-checked LLMs only)"]
    end
    ZoneEdge --> API
    API --> ZoneCore
    API --> ZoneData
    Source --> ExternalGit["GitHub / GitLab"]
    Gateway --> ExternalAI["AI Providers"]
```

## 30. Complete End-to-End System Data Flow

```mermaid
flowchart LR
    Repo["GitHub Repo + Secrets"] --> Source["Source Broker (Detector + Sync)"]
    Source --> Builder["DAG Pipeline Builder + actionlint"]
    Builder --> Actions["GitHub Actions 8-Phase Scanners"]
    Actions --> Reconcile["Reconciler + Parsers + Coverage Guard"]
    Reconcile --> Security["Normalized Security Center & Logs"]
    Security --> Agents["AI Agents + 17 MCP Tools + pgvector RAG"]
    Agents --> Approval["Diff Proposal + SHA-256 Human Approval"]
    Approval --> Verify["Isolated PR Branch + Verification Run"]
    Verify --> Memory["Verified RAG Knowledge Loop"]
```

