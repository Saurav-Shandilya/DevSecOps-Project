# Security Center

The **Security Center** (`/workspaces/:id/security`, backed by `services/api/devsecops/scanning/api.py`) aggregates normalized findings across all scanners (`Semgrep`, `Bandit`, `Gosec`, `Gitleaks`, `Trivy`, `Grype`, `Hadolint`, `Syft`, `OWASP ZAP`, and `Snyk`), surfaces policy blocks, and tracks remediation status.

![Security Center](../screenshots/phase4/security-center.png)

## Finding Normalization & Secret Redaction

Every ingested finding conforms to one normalized structure (`security_findings`):
- **Identifiers:** `scanner`, `category` (`secret`, `dependency`, `configuration`, `source`, `passive`), `rule`, `severity` (`critical`, `high`, `medium`, `low`, `info`, `unknown`), `cwe`, `advisories` (`CVE-*` / `GHSA-*`).
- **Location & Component:** `file`, `line`, `package`, `installed`, `fixed`, `purl`.
- **Mandatory Redaction:** Raw matched secret strings and unredacted code blocks are stripped at ingest time (`parsers.py`)—never stored in `security_findings` or returned to the UI.

![Redacted Secret Finding](../screenshots/phase4/secret-finding-redacted.png)

## Coverage Verification & Organization Policies

- **Report Provenance (`GET /security/reports`):** Lists every scanner report with its `image_digest`, `scanner` version, `database_updated_at`, and `status` (`completed`, `unavailable`, `failed`).
- **SBOM Downloads (`GET /security/reports/{id}/download`):** Download verified CycloneDX and SPDX JSON artifacts emitted by Syft.
- **Organization Policy (`GET / PUT /security/policy`):** Define workspace severity gates (e.g., block release when `critical > 0` or `high > threshold` or when mandatory scanner coverage is missing).
- **Direct Actions:** Filter findings by project, severity, scanner, or disposition (`open`, `accepted`, `false_positive`, `resolved`), submit review dispositions, launch AI security analysis, or click **Remediate Finding**.

