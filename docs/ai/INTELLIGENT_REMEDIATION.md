# Intelligent Remediation Lifecycle

**DevSecOps Project** treats automated code fixing as a **governed, deterministic compiler-like pipeline** (`services/api/devsecops/remediation/`) rather than uncontrolled raw file rewriting.

## 5-Stage Remediation Pipeline

1. **Candidate Resolution & Scoped Evidence (`proposals.py`):**
   - Accepts either an execution failure (`build`, `test`, `dockerfile`, `scan` stage) or a specific `finding_id` (`dependency`, `dockerfile`, `source`, `configuration`).
   - Resolves candidate target files cleanly from GitHub (`_github_target_candidates`, stripping leading slashes and verifying safe relative paths) or admitted fixture tarballs (`source_file`).
2. **Patch Generation (`ai-gateway` + deterministic lockfile tools):**
   - Requests structured line-edit coordinates (`file_path`, exact `search_text`, `replacement_text`, rationale) from the configured AI model (`remediation` override or workspace default), rejecting outputs that introduce credentials (`redact()`), unchanged text, or missing anchors.
   - Assembles a canonical unified diff + SHA-256 `patch_sha256`.
3. **Deterministic Pre-Apply Validation (`remediation-writer` / `writer.py`):**
   - Validates the diff cleanly against the pinned `base_commit` Git tree (`validate`), checking path traversal, conflict markers, and patch applicability prior to review.
4. **Human Approval & Isolated Write (`governance.py`, `providers.py`):**
   - Locks `Approval` digest against `(scope, patch_sha256, base_commit, action, config_revision, pipeline_version, policy_revision)`.
   - On `apply`, pushes the patch strictly to isolated branch `remediation-<proposal_id>` (`[skip ci]`) and opens/synchronizes a Pull Request (`sync-pr`). Never pushes to `main` directly.
5. **Independent Verification (`verification.py`):**
   - Executes a fresh pipeline run pinned to the isolated branch head commit (`Attempt`).
   - Verifies comparable scanner coverage (`Semgrep`, `Trivy`, `Grype`, `Hadolint`, etc.) and passing build/test assertions before recording `verified` and indexing the fix in `ai_documents`.

