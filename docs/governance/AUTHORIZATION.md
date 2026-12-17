# Authorization & RBAC Architecture

Every API call, SSE stream, artifact download, MCP query, and async task enforces tenant and role authorization through shared FastAPI dependencies (`workspaces.py`, `repositories/project_scope.py`).

## Dependency Enforcement Chain

1. **`Principal` (`security.py`):** Resolves authenticated `User` from SHA-256 hashed session cookie (rejecting revoked/expired sessions with HTTP `401`).
2. **`Scope` (`workspaces.py`):** Queries `memberships` for `(organization_id, user_id)`, sets `SET LOCAL app.organization_id`, and returns workspace role (`owner`, `admin`, `developer`, `viewer`). Foreign users receive `403`/`404`.
3. **`ScopedProject` (`project_scope.py`):** Confirms `Project` exists inside the active `organization_id`, enforcing project status (`require_active`) for mutating builds, pipelines, and remediations.
4. **`require_role(scope, ALLOWED_ROLES)`:**
   - `MANAGERS` (`owner`, `admin`): Required for connections, variable writes, AI provider CRUD/routing, workflow sync/push, policy changes, and remediation/deployment approvals.
   - `BUILDERS` (`owner`, `admin`, `developer`): Required for pipeline runs, remediation proposal creation, finding reviews, and interactive AI investigations.
   - All workspace members (`viewer+`): Permitted read-only views of overviews, logs, findings, and reports inside authorized projects.

