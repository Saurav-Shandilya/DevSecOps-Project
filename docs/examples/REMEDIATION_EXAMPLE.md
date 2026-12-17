# Example: End-to-End Governed Remediation Walkthrough

This walkthrough traces a genuine verified remediation flow recorded in [docs/phase6-remediation.md](../phase6-remediation.md) alongside live GitHub Pull Request remediation behavior.

## Scenario A: Build Failure Fix (`settings.json` / Config Error)

1. **Detection:** Pipeline Run `1f9b5896-...` fails Stage `Build` with exit code `1`.
2. **AI Diagnosis:** Investigation worker routes `build_failed` -> `build` agent -> calls `pipeline_logs`, `build_results`, and `pinned_repository_file`, pinpointing mismatch in `settings.json`.
3. **Patch Proposal:** Remediation service generates structured line edit (`"entries": 2` -> `"entries": 3`), constructs unified diff (`patch_sha256: 40d20932...`), and validates cleanly against pinned base tree (`10ee04f9...`).
4. **Human Approval Gate:** Workspace manager reviews the Monaco diff and clicks **Approve** (`Approval d3fe4880...`). Self-approval on multi-manager workspaces returns `HTTP 403`; solo managers can approve cleanly.
5. **Isolated Apply & Re-Verification:**
   - Writer creates isolated commit `13b212c3...` on branch `remediation-<id>` (or commits & opens PR on GitHub with `[skip ci]`). `main` stays untouched.
   - Fresh verification pipeline (`8e5eb188-...`) runs against the new commit: Build passes, Test passes (`1/1`), all `5` scanner reports retain comparable coverage, and verification state marks **Resolved** + saves verified summary to `ai_documents` (`verified_build_fixes`).

## Scenario B: Negative Control (Unresolved Fix Blocked From Closing)

When a deterministic draft mutated `"entries": 2` to `4`, it passed approval and Git branch creation cleanly (`0b7577ee...`), but the verification pipeline still failed. The verifier recorded **`unresolved`**, refusing to mark the incident fixed until a new diff generated a fresh checksum and fresh approval.

