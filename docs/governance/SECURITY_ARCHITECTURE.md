# Security Architecture

**DevSecOps Project** is architected around strict **defense-in-depth**: no single compromised service, unprivileged user session, malicious repository file, or hostile AI response can access plaintext secrets or foreign organization data.

## Core Security Pillars

1. **Five Isolated Network Zones (`compose.yaml`):**
   - `edge`: Nginx TLS `:8443` only
   - `services`: East-west authenticated internal RPC (`hmac.compare_digest` tokens)
   - `data`: `postgres` and `redis` unreachable from `vault`, `source`, `ai-gateway`, `remediation-writer`, and external runners
   - `source-egress` & `model-egress`: Dedicated external gateways preventing arbitrary container SSRF
2. **Forced PostgreSQL Row-Level Security (`FORCE ROW LEVEL SECURITY`):**
   - Application traffic runs as non-owner `app_runtime`, evaluating `app.organization_id` at the PostgreSQL planner layer on every read and write.
3. **Write-Only AES-256-GCM Secret Vault (`vault.py`):**
   - Credentials seal immediately on ingress with purpose/org/subject Additional Authenticated Data (`AAD`) bindings. Plaintext values never return over REST/SSE, never enter `ai_documents`, and never render in UI logs.
4. **Input & Output Redaction (`contracts.py`, `parsers.py`, `worker_api.py`):**
   - Scanner outputs, MCP tool results, inference prompts, and execution logs scrub private key headers, GitHub/GitLab PAT formats (`gh[pousr]_`, `github_pat_`, `glpat-`), AWS keys (`AKIA*`), OpenAI/Stripe-like `sk-` tokens, and `Bearer` headers cleanly.
5. **Immutable Audit & Secret Event Ledgers:**
   - Administrative, membership, secret version, policy, remediation decision, and deployment events record append-only timestamps and actor attribution in `audit_logs`, `secret_audit_logs`, `remediation_events`, and `delivery_events`.

