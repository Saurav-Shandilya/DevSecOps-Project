# Remediation Guide

The **Remediation Workspace** (`/workspaces/:id/remediation`) turns confirmed build failures, test failures, and security findings into deterministic, human-approved code and configuration patches verified through fresh CI execution.

![Monaco Remediation Diff](../screenshots/phase6/monaco-diff.png)

## How Remediation Works End-to-End

1. **Trigger Proposal (`POST /projects/{id}/remediation/proposals`):**
   - Start from a failed pipeline stage (**Launch Remediation**), a security finding, or AI analysis.
   - Supported GitHub & fixture targets include `build`, `test`, `dockerfile`, `dependency`, `scan` (including Semgrep/Bandit/Gosec/Trivy findings), and `source` errors.
2. **Evidence-Grounded Patch Synthesis (`proposals.py`):**
   - Fetches exact pinned file candidates from GitHub (`_github_target_candidates`) or the fixture archive.
   - Calls the configured AI provider via `ai-gateway` using structured JSON output (`edit` locating exact line match + replacement) or deterministic lockfile/advisory resolution.
   - Runs strict safety & credential validation (`remediation-writer` / `redact()`).
3. **Review Diff & Risk in Monaco Editor:**
   - Displays read-only before/after unified diff, affected paths, target commit SHA, and risk classification.
4. **Human Approval & Apply (`approve` -> `apply`):**
   - Once approved in **Approval Center**, clicking **Apply** (or **Approve and apply**) creates an isolated branch (`remediation-<proposal_id>`), commits the validated diff with `[skip ci]`, and opens a GitHub Pull Request (`sync-pr`).
5. **Independent Verification & Comparison:**
   - A commit-pinned verification pipeline executes on the new branch (`Attempt`).
   - Open **Comparison View** (`/remediation/:projectId/:proposalId/comparison`) to inspect side-by-side Before vs. After build status, test pass/fail deltas, and scanner findings/coverage before marking the issue resolved.

![Before and After Comparison](../screenshots/phase6/comparison.png)

