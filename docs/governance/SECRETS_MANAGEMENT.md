# Secrets Management Architecture

**DevSecOps Project** guarantees **write-only secret semantics** across repository PATs/Apps, AI provider API keys, webhook secrets, and project runtime environment variables.

## Vault Microservice (`services/api/devsecops/repositories/vault.py`)

The `vault` container holds `VAULT_MASTER_KEY` (32-byte AES-256 key) exclusively:
- **Envelope Encryption:** Uses **AES-256-GCM** with deterministic Additional Authenticated Data (`AAD`) encoding `(purpose, organization_id, subject_id)`.
- **Purpose Segregation:** Ciphertexts sealed for `purpose="integration"` cannot be unsealed by `ai-gateway` (`purpose="ai-provider"`), and vice versa.
- **No Database Credentials:** `vault` connects only to the `services` network—even a full memory dump of `vault` yields zero PostgreSQL connection strings.

## Write-Only Lifecycle in UI, Logs & GitHub Actions

1. Users paste secret values into masked password inputs (`is_secret: true`, `SecretStr`).
2. `api` passes inputs immediately to `POST /v1/seal` and discards plaintext objects in memory—persisting only ciphertext bytes in Postgres (`provider_connections`, `environment_variable_versions`, `ai_model_providers`).
3. Subsequent GET calls return only metadata (`has_key: true`, `masked: true`, `version`, `digest`).
4. When pushing environment secrets to GitHub Actions, `source` fetches decrypted material momentarily and re-encrypts it using the repository's **PyNaCl Libsodium SealedBox** public key before posting to GitHub.
5. `secret_audit_logs` records an immutable trail (`created`, `rotated`, `revoked`, `leased`, `synced_to_github`) without secret values.

