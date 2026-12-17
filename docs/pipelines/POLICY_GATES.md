# Execution & Security Policy Gates

Policies in **DevSecOps Project** enforce non-bypassable quality and security barriers at both the **Organization Level** (`organization_scan_policies`) and **Pipeline Execution Level** (`execution_policies`).

## Organization Scan Policies (`scanning/policy.py`)

Admins configure default workspace thresholds via `GET/PUT /api/v1/organizations/{org_id}/security/policy`:
- **Severity Blocking Thresholds:** Define counts or zero-tolerance rules for unresolved `critical`, `high`, or `medium` findings.
- **Approved Exception Handling (`remediation_finding_reviews`):** Findings marked `false_positive` or `accepted` (with explicit expiration timestamp and human reviewer attribution) are excluded from blocking gates until expiry.
- **Database Freshness Limits:** Offline workers enforce `DB_AGE` bounds (`72` hours for Trivy DB, `120` hours for Grype DB) so stale vulnerability feeds cannot claim clean scans.

## Missing Coverage & Unavailable Stages (`policy_gate`)

A core security principle of the platform is **blocking silent false greens**:
- If a required scanner fails cleanly (`exit != 0`), times out, lacks an approved `subject_digest` (`trivy-image`, `grype-image`), or omits `manifest.json` provenance, its stage/report records `unavailable` or `failed`.
- **Verification Comparison Guard (`verification.py`):** During remediation re-verification, if a scanner passed before or failed after due to missing comparable coverage, the verifier refuses to mark the finding resolved (`unresolved`).
- **Release Gate Enforcement (`releases/service.py`):** Release creation evaluates `release_readiness`, surfacing explicit `blockers` lists whenever build artifacts, tests, SBOMs, or mandatory scanner reports are absent or failing.

