# Human Governance & Approval Center

No automated agent or worker in **DevSecOps Project** can self-approve source edits or production deployments. Every sensitive mutation passes through the centralized **Approval Center** (`/workspaces/:id/approvals`).

![Approval Center](../screenshots/phase6/approval-center.png)

## Cryptographic Approval Binding

Every `Approval` record generated in `remediation/governance.py` binds the reviewer's sign-off to an immutable tuple (`approval_binding`):
- `scope` (`organization_id`, `project_id`)
- `patch_sha256` (exact cryptographic digest of unified diff)
- `base_commit` (exact pinned commit SHA)
- `action` (`apply_remediation`, etc.)
- `configuration_revision`, `pipeline_version`, and `policy_revision`
- `expires_at` timestamp (expired approvals automatically lock to `expired`)

If the underlying diff, base branch commit, or workspace policy changes by even one byte after approval, `apply` rejects execution before opening Git.

## Reviewer Rules: Team vs. Solo Operators

- **Multi-Manager Workspaces (`> 1` workspace managers):** Dual-control is enforced (`creator != approver`). Requesting self-approval returns HTTP `403`. Another `owner` or `admin` (or explicitly assigned reviewer) must approve, reject, or request revision.
- **Sole-Manager Workspaces (`manager_count == 1`):** `self_approval_permitted()` allows the single workspace owner/admin to approve and apply patches cleanly while logging full immutable decision & audit events (`remediation_decisions`, `remediation_events`).

## Available Review Decisions

- **Approve and apply** (`approved` -> dispatch apply on isolated branch/PR)
- **Reject proposal** (`rejected` -> blocks application; target branch untouched)
- **Request revision** (`revision_requested` -> creates a new patch revision requiring fresh approval)
- **Revoke approval** (`revoked` -> cancels unused approval prior to execution)

