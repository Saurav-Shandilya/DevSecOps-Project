# Team Presentation Guide & Speaker Notes — DevSecOps Project

Use this companion guide alongside [DevSecOps-Project-Team-Presentation.pdf](DevSecOps-Project-Team-Presentation.pdf) (and editable source [DevSecOps-Project-Team-Presentation.html](DevSecOps-Project-Team-Presentation.html)) when preparing or rehearsing a team presentation.

---

## Suggested Presenter Split (For 2–4 Team Members)

- **Speaker 1 (Slides 1–5): Problem, Vision & Architecture** — Introduces DevSecOps Project, explains why existing CI/scanner workflows fragment teams, and walks through the 10-container network-segmented architecture and verified tech stack.
- **Speaker 2 (Slides 6–9): Onboarding, Pipelines & Security Center** — Demonstrates Detector v2.0.0, visual React Flow DAG generation + `actionlint`, Direct Push workflow sync without CI loops, live monitoring + Terminal Control Plane, and 10 normalized scanners.
- **Speaker 3 (Slides 10–13): Multi-Agent AI, MCP/RAG & Governed Remediation** — Explains the 8 read-only agents + 17 MCP tools, BYO AI (`OpenRouter`/hosted/local), `pgvector` RAG, cryptographic SHA-256 approvals, independent re-verification, and PostgreSQL Forced RLS.
- **Speaker 4 (Slides 14–15): AWS EC2 Deployment, Status & Live Demo** — Covers `.github/workflows/deploy-ec2.yml`, honest maturity status, and runs the 5-minute live walkthrough on `GoTask-API`.

---

## Slide-by-Slide Speaker Notes

### Slide 1 — Cover
- **Key message:** DevSecOps Project is an Agentic AI-powered DevSecOps **control plane**—not just a CI script runner or unconstrained chatbot. Emphasize the 6-step loop: **Detect -> Analyze -> Plan -> Remediate -> Verify -> Learn**.

### Slide 2 — Problem Statement
- **Key message:** Teams already have Semgrep, Trivy, Gitleaks, and GitHub Actions—but assembling them per repo, correlating failures across raw logs, avoiding false-green builds from broken scanners, and safely fixing issues with AI takes immense manual effort.

### Slide 3 — Proposed Solution
- **Key message:** We preserve GitHub Actions as the execution engine while centralizing detection, visual workflow DAG authoring, policy gates, multi-agent triage, and verifiable patch approval.

### Slide 4 — System Architecture & Network Zones
- **Talking point:** Highlight the trust boundaries cleanly: `web` is the only edge container; `vault` holds `VAULT_MASTER_KEY` with **zero database credentials**; `source` and `ai-gateway` are separated into distinct egress networks (`source-egress`, `model-egress`) with SSRF protection.

### Slide 5 — Technology Stack
- **Talking point:** Mention exact modern versions (`React 19.2.3`, `FastAPI 0.166.0`, `PostgreSQL 18 + pgvector 0.8.2`, `Redis 7.4`, `actionlint 1.7.12`, 10 scanners + Snyk) verified straight from lockfiles and Dockerfiles.

### Slide 6 — Workspace & Onboarding
- **Talking point:** Show how the Workspace Setup Gate guides users cleanly to connect GitHub and an AI model first, and how Detector v2.0.0 scans up to `24 MiB` tarballs strictly in memory without executing untrusted code.

### Slide 7 — Visual Pipeline Builder & 8 Logical Phases
- **Talking point:** Contrast our generated 8-phase DAG with hand-written YAML. Highlight the UX polish built for GitHub Actions: `actionlint 1.7.12` checks YAML before sync, and **Direct Push** stamps `[skip ci]` + uses `paths-ignore` so sync commits never fire duplicate CI runs.

### Slide 8 — Live Execution Monitoring & Terminal Control Plane
- **Talking point:** Point out both the browser **Stage Failure Analysis & Action Report** (logs, stage fix agent, remediation trigger right in context) AND our full interactive **Terminal Control Plane** (`./devsecops-cli` / `.\devsecops-cli.ps1` and browser `/terminal`).

### Slide 9 — Security Center & 10 Scanners
- **Talking point:** Emphasize two key security safeguards: inline suppression flags like `# nosec` are ignored so security gates stay genuine, and secret strings (`Gitleaks --redact=100`) never persist plaintext in database rows or UI screens.

### Slide 10 — Multi-Agent AI & MCP
- **Talking point:** Explain **Level 2 semi-autonomous AI**: 8 domain agents use **17 read-only MCP tools** (`readOnlyHint: True`, `3s` SQL timeout) and must cite database `evidence_id` records checked by `source_exists()` so hallucinations are flagged cleanly as unverified hypotheses.

### Slide 11 — BYO AI Providers & pgvector RAG
- **Talking point:** Show how organizations keep flexibility across 10 providers (`OpenRouter`, `OpenAI`, `Gemini`, `Anthropic`, `DeepSeek`, `Groq`, local `Ollama`/`LM Studio`), assign cheap fast models vs strong reasoning models per agent, and learn **only from fixes verified by fresh CI runs**.

### Slide 12 — Governed Remediation & Verification
- **Talking point:** Walk through the safety lock: AI proposes a diff -> Git tree check validates -> Human clicks Approve bound to a SHA-256 digest of diff + commit + policy -> Push creates an isolated `remediation-<id>` PR -> Independent CI rerun must pass with comparable scanner coverage before closing.

### Slide 13 — Security Architecture & Multi-Tenancy
- **Talking point:** Highlight PostgreSQL **`FORCE ROW LEVEL SECURITY`** on `app_runtime`, AES-256-GCM AAD sealing in `vault`, `PyNaCl SealedBox` GitHub secret sync, and protection against SSRF / Zip-slip archive bombs.

### Slide 14 — AWS Deployment & Honest Status
- **Talking point:** Be transparent with evaluators: Phases 1–6, GitHub Actions BYO workflows, 10 scanners, MCP/RAG, and EC2 CI/CD (`deploy-ec2.yml`) are implemented and verified; cloud cluster auto-deployers (Phase 7 completion), full GitLab live runner reconciliation, K8s Helm charts, and an OSS `LICENSE` remain roadmap items.

### Slide 15 — Live Demo Flow & Q&A Prep
- **Tip:** Before the live talk, ensure your demo workspace on `https://3.108.172.154:8443/` has GitHub + OpenRouter connected, keep one completed and one failed `GoTask-API` run open in browser tabs as instant backup, and keep `./devsecops-cli` open to impress with terminal orchestration.

---

## Anticipated Evaluator Q&A

1. **Q: Why use GitHub Actions instead of building your own Docker runner pool for everything?**  
   *A:* Organizations already invest in GitHub Actions compute. Acting as the intelligent control plane preserves native CI compute while solving orchestration, security normalization, AI triage, and verification cleanly—and we also maintain an isolated local fixture worker for offline testing.
2. **Q: What stops a prompt injection in source code or logs from modifying `main`?**  
   *A:* Three barriers: (1) all 17 MCP tools are read-only; (2) remediation writes never touch `main`, pushing only to `remediation-<id>` branches; (3) pushes cannot happen without explicit human Approval bound to a SHA-256 digest of the diff and base commit.
3. **Q: How do solo developers approve their own remediation patches if four-eyes review is enforced?**  
   *A:* `remediation/governance.py` inspects the active workspace manager count: when multiple managers exist, self-approval returns HTTP `403`; when operating as a sole manager (`manager_count == 1`), sole-manager approval is allowed cleanly while still requiring full SHA-256 binding and independent re-verification.

