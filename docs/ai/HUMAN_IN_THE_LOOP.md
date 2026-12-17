# Human-in-the-Loop Governance Model

**DevSecOps Project** enforces **Level 2 semi-autonomous AI**: models assist with diagnostics and patch drafting, while **humans remain cryptographically bound decision-makers** for repository mutations, finding dispositions, and production rollouts.

## Architectural Separation of Authority

| Operation | Automated AI Capability | Mandatory Human Gate | Code Enforcement |
| --- | --- | --- | --- |
| Read logs, findings & pinned files | Autonomous (within MCP tool limits) | None required after workspace & project AI sharing opt-in | `evidence.py` (`readOnlyHint: True`) |
| Synthesize unified diff proposal | Autonomous draft (`Patch`) | Cannot apply or create remote branch automatically | `proposals.py` |
| Commit remediation PR / branch | **Forbidden directly** | Explicit **Approve** in Approval Center bound to `patch_sha256` + `base_commit` + `expires_at` | `governance.py`, `api.py` (`apply`) |
| Suppress / accept security finding | Recommends disposition | Human reviewer records `FindingReview` reason & expiry date | `remediation_finding_reviews` |
| Production deployment release | Release Agent summarizes readiness | Human **Delivery Approval** + short-lived GitHub OIDC authorization | `deployments/`, `oidc.py` |

## Anti-Tampering Guarantees

- **No Post-Approval Diff Mutation:** PostgreSQL constraints and API checks reject any attempt to edit a `Patch` after approval or apply an approval whose diff digest, base commit, configuration, or policy revision drifted (`409` conflict).
- **Approval Expiration:** Unused approvals automatically expire (`expires_at <= now()`).
- **Cross-Tenant & Role Rejection:** Non-managers (`viewer`, `developer`) and foreign organization users receive deterministic HTTP `403`/`404` responses verified in `test_phase6.py`.
- **Dual Control vs. Solo Workspace Support:** When multiple workspace managers (`owner`/`admin`) exist, creator self-approval returns `403` to enforce four-eyes review; when only a single manager exists in a personal/demo workspace (`manager_count == 1`), sole-manager self-approval is permitted with full audit logging (`self_approval_permitted()`).

