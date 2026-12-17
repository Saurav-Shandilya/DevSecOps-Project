# Threat Model & Mitigations

Structured STRIDE-aligned threat analysis of **DevSecOps Project** mapped directly to verified security mechanisms in the codebase.

| Threat Vector | Targeted Trust Boundary | Concrete Mitigations Implemented | Source Module |
| --- | --- | --- | --- |
| **Credential Exfiltration via UI / Logs / Prompts** | Public API, AI context, Logs, Scanners | AES-256-GCM vault sealing on ingress; write-only API contracts (`SecretStr`, `has_key`); `redact()` scrubbing tokens/keys across MCP tools, LLM prompts, and scanner JSON (`--redact=100`). | `vault.py`, `agents/contracts.py`, `scanning/parsers.py` |
| **Prompt Injection Causing Unwanted Repo Writes** | Untrusted repo files / logs entering LLM context -> Remediation | All 17 MCP tools enforce `readOnlyHint: True`; diff changes pass deterministic tree check (`writer.py`), strict path regex (`_github_target_candidates`), human SHA-256 `Approval`, and isolated branch PR only. | `evidence.py`, `remediation/{governance,proposals,writer}.py` |
| **Cross-Tenant Data Access (IDOR / BOLA)** | Shared API & multi-tenant Postgres | Mandatory URL org/project scoping (`Scope`, `ScopedProject`), forced PostgreSQL RLS (`app.organization_id`), AAD tenant-bound Vault decryption (`org_id` + `subject_id`). | `security.py`, `workspaces.py`, `migrations/20261210_01+` |
| **Server-Side Request Forgery (SSRF)** | Custom AI endpoint URLs / Git hosts | strict `endpoint()` allowlists (`DEFAULT_ENDPOINT`, `AI_APPROVED_ORIGINS`, `AI_LOCAL_MODEL_ORIGINS`), port allowlists, DNS/IP blocking of loopback/link-local/IMDS (`168.63.129.16`, `100.100.100.200`, IPv4-mapped IPv6). | `agents/providers.py` |
| **Zip-Slip / Archive Bomb in Repos & Artifacts** | GitHub tarball discovery & ZIP report uploads | In-memory `LimitedReader` (`24 MiB` tar / `96 MiB` expanded / `8000` files); filename regex `SAFE_ARTIFACT`; traversal checks blocking `..` / `/` / `\` in extracted entries. | `repositories/detection.py`, `pipelines/worker_api.py` |
| **Post-Approval Diff / Policy Tampering (TOCTOU)** | Delay between reviewer sign-off and branch push | Cryptographic `approval_binding` locks `patch_sha256`, `base_commit`, `action`, `configuration_revision`, `pipeline_version`, and `policy_revision`; `apply` rejects any drift (`409`). | `remediation/governance.py` |
| **Scanner Suppression / False Green Builds** | Inline `# nosec`, `# nosemgrep`, or broken scanners | Scanners disable inline ignores (`--ignore-nosec`, `--disable-nosem`, `-nosec=true`, `--ignore-gitleaks-allow`); missing comparable coverage blocks verification pass (`verification.py`). | `services/worker/scanners.py`, `github_workflow.py` |
| **Webhook Spoofing & Delivery Replay** | Public `/webhooks/github` & `/webhooks/gitlab` ingress | Constant-time HMAC-SHA256 / token verification inside `vault`; unique delivery ID tracking (`github_app_deliveries`, `webhook_deliveries`). | `repositories/webhooks.py` |

