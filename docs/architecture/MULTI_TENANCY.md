# Multi-Tenancy & Tenant Isolation

**DevSecOps Project** enforces defense-in-depth multi-tenant isolation across API dependencies, PostgreSQL Row-Level Security (RLS), cryptographic vault bindings, Redis keys, and Git/artifact storage namespaces.

## Four Layers of Tenant Isolation

| Layer | Mechanism | Code Location |
| --- | --- | --- |
| **1. URL & Auth Resolution** | All operational routes nest under `/api/v1/organizations/{organization_id}/...`; `Scope` verifies active membership in `memberships` and `ScopedProject` verifies project ownership (`organization_id == project.organization_id`). | `workspaces.py`, `repositories/project_scope.py` |
| **2. Database Forced RLS** | Non-owner DB runtime role (`app_runtime`) connects with `FORCE ROW LEVEL SECURITY`. Every transaction binds `SET LOCAL app.organization_id = '<uuid>'`, causing PostgreSQL itself to filter out foreign tenant rows. | `security.py`, `infra/postgres/10-runtime-role.sh`, `migrations/versions/20261210_01+` |
| **3. Vault AAD Cryptographic Binding** | Every sealed API key or environment secret passes Additional Authenticated Data (`purpose`, `organization_id`, `subject_id`) to AES-256-GCM. A ciphertext row moved across tenants fails GCM tag verification cleanly. | `repositories/vault.py`, `repositories/connections.py` |
| **4. Isolated Git Refs, Memory & Leased Artifacts** | Private Git remediation bare volumes namespace refs by `org/project/proposal`; `ai_documents` filters strictly on `(organization_id, project_id)` and checks `ai_project_sharing` opt-in before external LLM calls. | `remediation/writer.py`, `agents/evidence.py`, `agents/memory.py` |

## Cross-Tenant Access Behavior

By design (validated in `test_foundation.py`–`test_phase6.py`), requesting a resource UUID belonging to another organization returns **HTTP `403` or `404`** consistently without confirming whether that UUID exists in another workspace.

