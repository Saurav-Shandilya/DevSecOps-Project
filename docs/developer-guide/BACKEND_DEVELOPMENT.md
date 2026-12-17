# Backend Development Guide

Conventions for extending FastAPI routers, domain services, Pydantic contracts, and background workers cleanly in `services/api/devsecops/`.

## Request Authorization & Scoping Pattern

Every project- or organization-scoped endpoint MUST declare workspace/project dependencies from `workspaces.py` and `repositories/project_scope.py`:

```python
@router.post("/example")
def endpoint_example(db: DB, project: ScopedProject, scope: Scope, actor: Principal):
    require_role(scope, MANAGERS)      # Enforce RBAC role (e.g. owner/admin)
    require_active(project)            # Reject archived/deleted projects
    ...
```

- `DB` yields the transactional SQLAlchemy session bound via `SET LOCAL app.organization_id`.
- For mutations sensitive to concurrent requests (e.g., onboarding transitions, approvals, pipeline runs), call `lock_project()`, `lock_workspace_role()`, or `locked_run()` (`SELECT ... FOR UPDATE`).

## Strict Typed Contracts (`Contract`)

Inherit request/response models from `Contract` (`BaseModel` with `extra="forbid"` and `str_strip_whitespace=True`) and use `SecretStr` for any field carrying a token or password. Never log request models or headers carrying credentials.

## Error Semantics (`errors.py`)

Raise `Problem(status_code, error_code, detail)` for uniform RFC 9457-style structured JSON errors consumed natively by the frontend `Failure` component and `devsecops-cli`.

## Code Quality (`pyproject.toml`)

Keep Ruff clean (`ruff check services/api migrations`) including sorted imports (`I001`), zero unused variables (`F841`), and clean Python 3.12 typing.

