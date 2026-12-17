# Token Management & Scoped Leases

Credentials and operational tokens across **DevSecOps Project** follow strict least-privilege scoping, automatic expiry, and cryptographic binding.

## Token Categories

| Category | Lifetime / Scope | Encryption & Storage | Redemption Boundary |
| --- | --- | --- | --- |
| **User Session Cookies** | `SESSION_HOURS` (default `12h`, `1..72h`) | Raw random token in cookie; SHA-256 digest in `sessions` | Verified by `api` on every authenticated request |
| **GitHub/GitLab Integration Secrets** | Persistent until revoked/deleted | AES-256-GCM envelope (`purpose="integration"`) | Redeemed solely by `source` (`SOURCE_VAULT_TOKEN`) |
| **AI Provider API Keys** | Persistent until cleared/rotated | AES-256-GCM envelope (`purpose="ai-provider"`) | Redeemed solely by `ai-gateway` (`AI_VAULT_TOKEN`) |
| **Project Env Secrets (`environment_variables`)** | Versioned (`environment_variable_versions`) | AES-256-GCM envelope (`purpose="env-variable"`) | Redeemed via `executor` secret leases or `source` GitHub variable sync |
| **Worker Execution Leases (`execution_workers`)** | `45` seconds (`LEASE_SECONDS`) | Single-attempt token digest stored on broker | Local `worker` via `FIXTURE_WORKER_TOKEN` |
| **Execution Secret Leases (`execution_secret_leases`)** | `35` seconds (`SECRET_SECONDS`) | Issued only for active claimed attempt | Consumed once per attempt before expiration |
| **Inter-Service Shared Secrets** | Process env static tokens | `.env` `32`-byte random hex (`INTERNAL_TOKEN`, etc.) | Constant-time `hmac.compare_digest` verification |

