# Security Scanners and Governance Rules — DevSecOps Project

DevSecOps Project integrates ten containerized static, secret, dependency, container, SBOM, and passive dynamic analysis scanners plus optional external Snyk support. All findings are normalized into a canonical schema (`security_findings`) scoped strictly to `(organization_id, project_id)` with automated secret redaction and coverage enforcement.

For complete guides, see [docs/pipelines/SECURITY_SCANNERS.md](docs/pipelines/SECURITY_SCANNERS.md), [docs/user-guide/SECURITY_CENTER.md](docs/user-guide/SECURITY_CENTER.md), and [docs/developer-guide/ADDING_SCANNERS.md](docs/developer-guide/ADDING_SCANNERS.md).

## Inventory & Pinned Versions

Verified from [services/api/devsecops/pipelines/github_workflow.py](services/api/devsecops/pipelines/github_workflow.py), [services/worker/Dockerfile.scanners](services/worker/Dockerfile.scanners), and [services/worker/runner.py](services/worker/runner.py):

| Scanner Key | Category | Pinned Version | Native GitHub Actions Image | Purpose |
| --- | --- | --- | --- | --- |
| `semgrep` | Source SAST | `1.145.0` | `semgrep/semgrep:1.145.0` | Multi-language static application security rules (`p/default` in GH / `local-sast.yml` offline) |
| `bandit` | Python SAST | `1.9.2` | `python:3.12-slim-bookworm` + `bandit==1.9.2` | Python AST vulnerability checks (`--ignore-nosec`) |
| `gosec` | Go SAST | `2.22.11` | `securego/gosec:2.22.11` | Go AST security inspection (`-nosec=true`) |
| `gitleaks` | Secret Detection | `8.24.3` | `ghcr.io/gitleaks/gitleaks:v8.24.3` | Regex/entropy secret detection with `--redact=100` |
| `trivy` | SCA & Config | `0.67.2` | `aquasec/trivy:0.67.2` | Filesystem dependencies (`vuln`) & IaC (`misconfig`) |
| `trivy-image` | Container Image | `0.67.2` | `aquasec/trivy:0.67.2` | OCI image vulnerability inspection bound to `subject_digest` |
| `grype` | Filesystem SCA | `0.121.3` | `anchore/grype:v0.121.3` | Secondary dependency CVE cross-check against `dir:/src` |
| `grype-image` | Container Image | `0.121.3` | `anchore/grype:v0.121.3` | OCI image vulnerability cross-check |
| `hadolint` | Container Lint | `v2.14.0` | `hadolint/hadolint:v2.14.0` | Dockerfile best-practice & security lint (`--disable-ignore-pragma`) |
| `syft` | SBOM | `v1.54.1` | `anchore/syft:v1.54.1` | Generates CycloneDX (`sbom.cdx.json`) & SPDX (`sbom.spdx.json`) |
| `zap` | Passive DAST | `2.16.1` (GH) / `2.17.0` (Worker) | `ghcr.io/zaproxy/zaproxy:2.16.1` | Passive HTTP security header/cookie/info checks against preview container |
| `snyk` | Optional External SCA | `1.1296.2` | `snyk/snyk:linux` | Enabled only when `snyk_enabled=true` and `SNYK_TOKEN` is provisioned |

## Normalization, Redaction & Coverage Enforcement

1. **Allowlisted Projection Only (`parsers.py`):** Raw source code snippets and secret payloads are stripped before persistence. Only structured identifiers (`scanner`, `category`, `rule`, `severity`, `file`, `line`, `cwe`, `advisories`, `package`, `installed`, `fixed`, `purl`) are stored.
2. **Inline Ignore Directives Disabled:** `--ignore-nosec` (Bandit), `-nosec=true` (Gosec), `--disable-nosem` (Semgrep), `--ignore-gitleaks-allow` (Gitleaks), and `--disable-ignore-pragma` (Hadolint) prevent silent suppression inside source code. Finding exceptions must go through governed review in `remediation_finding_reviews` with expiration timestamps.
3. **Provenance & Database Freshness:** Every report persists `image_digest`, `scanner` version, `ruleset` SHA-256 (offline), and `database_updated_at` (with max database age guards of `72h` for Trivy and `120h` for Grype in fixture execution).
4. **Missing Coverage Blocks False Green Signals:** If a mandatory scanner is unavailable, timed out, or lacks comparable coverage before/after remediation, policy gates mark the run blocked rather than passing silently.
