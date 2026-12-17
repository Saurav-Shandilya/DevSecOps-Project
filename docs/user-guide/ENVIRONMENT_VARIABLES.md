# Environment Variables & Secrets

DevSecOps Project enforces strict **write-only secret handling** for runtime configuration, database passwords, API tokens, and GitHub Actions workflow secrets.

![Environment Variables](../screenshots/phase2/environment-variables.png)

## Variable Classification & Storage

Managed under Project Onboarding or **Project Settings -> Environment Variables** (`variables.py`):

- **Environments:** Segregated per project environment (`development`, `staging`, `production`, etc. via `project_environments`).
- **Plain Config (`is_secret: false`):** Non-sensitive configuration visible in metadata reviews (`configuration_variable_refs`).
- **Masked Secrets (`is_secret: true`):** Immediately sealed via `vault` (`/v1/seal`). API responses return **only** variable name, classification, availability status, version number, and SHA metadata—never the stored value.

## Bulk `.env` Import & Version Control

![Dotenv Preview](../screenshots/phase2/dotenv-preview.png)

1. Paste or upload an `.env` block (`POST /variable-import/validate`).
2. Review detected variable names, collisions with existing keys, and client-exposure warnings before committing (`POST /variable-import/apply`).
3. Every update increments `environment_variable_versions` and appends an immutable entry in `secret_audit_logs`. Old versions can be revoked explicitly (`POST /variables/{name}/versions/{version_id}/revoke`).

## Synchronization to GitHub Actions

For runs dispatched to GitHub Actions (`POST /pipeline/github/variables/{environment}`), the `source` and `vault` services seal project variables using the repository's **PyNaCl Libsodium public key** directly via GitHub's encrypted Secrets/Variables APIs—never storing decrypted values inside workflow YAML files.

