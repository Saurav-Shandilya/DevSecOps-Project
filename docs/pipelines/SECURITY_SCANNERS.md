# Security Scanners Architecture

Detailed engineering guide for all scanners integrated into **DevSecOps Project** across both **GitHub Actions** (`github_workflow.py`) and the **Offline Fixture Worker** (`services/worker/scanners.py` & `Dockerfile.scanners`).

## Canonical Catalog & Normalization (`scanning/parsers.py`, `catalog.py`)

| Scanner | Scope | Key Flags & Anti-Bypass Controls | Output Format Ingested |
| --- | --- | --- | --- |
| `semgrep` | Source SAST | `--metrics off --disable-nosem --no-git-ignore` (`p/default` in GH, `/opt/devsecops/rules/local-sast.yml` offline) | Semgrep JSON (`results[]`) |
| `bandit` | Python SAST | `--ignore-nosec --exit-zero` | Bandit JSON (`results[]`) |
| `gosec` | Go SAST | `-no-fail -nosec=true` | Gosec JSON (`Issues[]`) |
| `gitleaks` | Secrets | `--redact=100 --ignore-gitleaks-allow --gitleaks-ignore-path /dev/null` | Gitleaks JSON array (rule/file/line/entropy; **no raw match stored**) |
| `trivy` | FS Vulns + Misconfig | `fs --scanners vuln,misconfig` (plus `db-version.json` timestamp check) | Trivy JSON (`Results[].Vulnerabilities / Misconfigurations`) |
| `trivy-image` | OCI Image Archive | `image` bound to `subject_digest` of built commit container | Trivy JSON |
| `grype` / `grype-image` | FS / Image SCA | Cross-checks packages & CVEs against `dir:/src` or OCI tar | Grype JSON (`matches[]`) |
| `hadolint` | Dockerfile | `--disable-ignore-pragma --no-fail -f json` | Hadolint JSON diagnostics |
| `syft` | SBOM Inventory | Emits CycloneDX (`sbom.cdx.json`) & SPDX (`sbom.spdx.json`) | Component inventory parsed into AI & release provenance |
| `zap` | Passive DAST | Boots built container locally, polls health URL, executes `zap-baseline.py -I` | OWASP ZAP JSON (`site[].alerts[]`) |
| `snyk` | Optional SCA | Uses `SNYK_TOKEN` only when `snyk_enabled=true` | Snyk JSON (`vulnerabilities[]`) |

## Deduplication & Provenance

- Dependency findings dedupe cleanly on `("dependency", primary_advisory, base_purl_or_pkg, installed_version)`.
- Static/secret findings dedupe on `(scanner, rule, file, line, package, installed)`.
- Max ingested report size is bounded (`1,550,000` bytes in worker, `LIMIT = 2500` items per report in `parsers.py`) to guard against OOM/DoS bombs.

