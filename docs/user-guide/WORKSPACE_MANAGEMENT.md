# Workspace Management

Workspaces correspond to PostgreSQL `organizations` and establish the outer boundary for projects, encrypted credentials, team memberships, AI budgets, scan policies, and audit trails.

![Workspace Overview Desktop](../screenshots/phase1/overview-desktop.png)

## Creating and Switching Workspaces

- After signing in for the first time, `/workspaces/new` creates your initial organization (`POST /organizations`).
- Multi-workspace users switch active tenants via the sidebar workspace selector or CLI (`workspaces` / `use`). Every browser route is scoped cleanly under `/workspaces/:id/...`.

## Mandatory Onboarding Gate (`setup-gate.tsx`)

Newly created workspaces display the **Workspace Setup Gate** until both prerequisites are satisfied:
1. At least one **GitHub** or **GitLab** provider connection exists (`GET /organizations/{id}/connections`).
2. At least one **AI Provider** profile is enabled (`GET /organizations/{id}/ai/providers`).

Account profile (`/account`) and Team invitations (`/team`) remain unlocked immediately even before setup completes.

## Role-Based Access Control (RBAC)

Membership roles stored in `memberships` enforce hierarchical permissions:

| Role | View Projects & Findings | Import & Run Pipelines | Manage Env Secrets & Scanners | Manage Team, Providers, AI Routing & Approvals |
| --- | --- | --- | --- | --- |
| `viewer` | Yes | No | No | No |
| `developer` | Yes | Yes | Own non-restricted actions | Can request reviews; cannot override manager-only policies |
| `admin` | Yes | Yes | Yes | Yes |
| `owner` | Yes | Yes | Yes | Yes (full administrative + audit log access) |

> Invitations (`/invitations`, `/invitations/accept`) expire automatically and verify matching account email addresses.

