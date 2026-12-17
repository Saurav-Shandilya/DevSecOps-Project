# Audit Logging Architecture

Every administrative, secret, security-review, remediation, and deployment decision in **DevSecOps Project** is written to append-only PostgreSQL audit tables bound to tenant scope and actor identity.

## Audit Tables Across Domains

| Table | Recorded Domain Events | Retention / Protection |
| --- | --- | --- |
| `audit_logs` | Organization creation, member role updates, invitations, provider connections, AI catalog/routing mutations, pipeline creation/launch | Org-scoped RLS; viewable by `owner` / `admin` at **Audit Log** (`/workspaces/:id/audit`) |
| `secret_audit_logs` | Environment variable additions, value rotations, bulk `.env` imports, revocations, GitHub Actions secret syncs | Metadata & actor attribution **only** — zero secret values stored |
| `remediation_events` & `remediation_decisions` | Patch generation, reviewer assignments, `approved` / `rejected` / `revision_requested` / `revoked` decisions, apply outcomes | Immutable decision trail linking proposal ID, actor ID, comment, and timestamp |
| `delivery_events` | Release gates, target updates, OIDC authorizations, rollout service health probe results, rollbacks | Ordered monotonically by `sequence` per deployment |

All audit tables carry explicit `actor_id` / `organization_id` / `created_at` columns for compliance exports and incident forensics.

