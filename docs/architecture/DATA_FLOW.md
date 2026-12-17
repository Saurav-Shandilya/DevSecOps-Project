# End-to-End Data Flows

This document traces how credentials, telemetry, security findings, and remediation patches move through **DevSecOps Project**.

## 1. Secret Write & Redemption Flow (Never Stored or Logged Plaintext)

```text
Browser / CLI ──(HTTPS SecretStr)──▶ API (never logs body)
                                      │ POST /v1/seal (purpose + org_id + subject_id)
                                      ▼
                                    Vault (AES-256-GCM w/ VAULT_MASTER_KEY)
                                      │ Returns opaque encrypted envelope
                                      ▼
                                  PostgreSQL (stored encrypted in provider_connections /
                                              environment_variables / ai_model_providers)
```

Plaintext redemption happens **only** at the boundary service requiring outbound use:
- `source` redeems `SOURCE_VAULT_TOKEN` -> fetches GitHub/GitLab APIs
- `ai-gateway` redeems `AI_VAULT_TOKEN` -> calls OpenRouter/OpenAI/Gemini/Anthropic/local LLM APIs
- `executor` redeems `EXECUTION_VAULT_TOKEN` -> issues 35-second scoped env leases to authorized local runs

## 2. Pipeline Generation, Execution & Scanner Ingestion Flow

1. **Detection:** `source` streams repo tarball -> in-memory `detection.py` emits `detection_reports` (`languages`, `dockerfiles`, `services`, `env_refs`).
2. **Compilation:** `pipelines/graph.py` & `github_workflow.py` synthesize the 8-phase DAG -> `actionlint 1.7.12` checks YAML -> saved as `github_workflow_revisions`.
3. **Dispatch & Execution:** `source` commits `.github/workflows/devsecops.yml` (`[skip ci]`) and triggers `workflow_dispatch`. GitHub runners pull pinned scanner images (`Semgrep`, `Gitleaks`, `Trivy`, `Grype`, `Hadolint`, `Syft`, `ZAP`) and upload artifacts.
4. **Reconciliation & Normalization:** `github_reconcile.py` downloads ZIP reports -> checks size/traversal bounds -> `scanning/parsers.py` extracts allowlisted finding fields (`rule`, `cwe`, `cve`, `package`, `fixed`, redacted location) -> `scanning/ingest.py` deduplicates and persists `security_findings` and updates `execution_test_results` / `execution_logs`.

## 3. Closed-Loop AI Investigation & Remediation Flow

1. **Queue:** Failure event or operator click writes an `ai_tasks` job (`ai-worker`).
2. **MCP Gather:** Specialized agent invokes read-only SQL/file MCP tools (`evidence.py`), automatically stripping credential regexes (`redact()`).
3. **Structured Inference:** `ai-gateway` sends redacted context + JSON Schema to configured BYO LLM, tracking tokens & micro-dollar cost.
4. **Proposal & Governance:** `remediation/proposals.py` constructs a unified diff -> `remediation-writer` verifies pinned base tree -> Reviewer signs SHA-256 `approval_binding` in Approval Center.
5. **Apply & Verify:** `source` / `remediation-writer` commits diff to `remediation-<id>` branch + opens PR (`[skip ci]`) -> fresh verification pipeline executes -> `verification.py` compares before/after metrics -> verified fix enters `ai_documents` (`pgvector`) RAG memory.

