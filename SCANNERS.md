# Scanner operations

## Local verification

The scanner image is separate from the API and its worker broker. Build it on the runner host and prepare public advisory data before starting the network-disabled fixture jobs.

```bash
./infra/scripts/setup-dev.sh
docker compose up --build --wait
docker build -f services/worker/Dockerfile.scanners -t devsecops-scanners:phase4 .
./infra/scripts/update-scanner-databases.sh
./infra/scripts/run-fixture-worker.sh
```

In the dashboard, open **Import & deploy**, choose **Try a synthetic repository**, then select **Synthetic security coverage**. Analyze the pinned commit and approve the Python build and test configuration. The scanner stages appear in the pipeline graph with detection evidence. Check **Security** on the execution and **Security Center** in the workspace to inspect sanitized JSON reports, matched advisories, source locations, and the CycloneDX component inventory. Use the workspace policy to require specific scanners or block on a severity threshold.

```bash
python3 examples/phase4/verify_scans.py --destination docs/evidence/phase4
```

## Coverage and qualification

| Scanner | Local adapter | Inputs |
| --- | --- | --- |
| Semgrep | Source JSON | Pinned local rule set and bounded repository snapshot |
| Bandit | Source JSON | Snapshot with Python source |
| Gosec | Source JSON | Go modules with locally available dependencies |
| Gitleaks | Redacted directory JSON | Pinned source tree and centrally configured rules |
| Trivy | Filesystem JSON | Manifest or lockfile and a current offline advisory database |
| Grype | Filesystem JSON | Cataloged source dependencies and a current offline advisory database |
| Hadolint | Dockerfile JSON | Detected Dockerfile path inside the snapshot |
| Syft | CycloneDX JSON | Source tree and detected dependency manifests |
| Trivy and Grype image modes | Pending OCI artifact contract | Immutable, authorized OCI artifact bound to the project and commit |
| OWASP ZAP | Passive report parser | Pending enrolled private preview and passive traffic evidence |
| Snyk | Optional connector pending | Operator-approved external integration and scoped credentials |

Scanner tags are pinned in the Dockerfile. Available registry digests are pinned for the fetched image layers, and report provenance records the runtime image ID. Dependency scans with missing, invalid, or old advisory metadata cannot satisfy a required check. The host refreshes the public database cache separately from repository jobs. The sandbox accesses that cache read-only and has no network.

The scanner JSON is accepted only from the fenced worker attempt. Stored results are a field-allowlisted projection linked to the raw input's checksum. Raw match strings, source excerpts, remediation payloads, HTTP evidence bodies, and integration credentials are kept out of the database, logs, exports and UI. Exported JSON retains normalized findings, version and ruleset information, and the SBOM component inventory. The platform never closes a finding simply because it disappears from a subsequent run.

The production runner, remote provider execution, OCI artifact delivery, and passive preview integration retain their own qualification requirements. Scanner evidence can inform future proposals. Security scanning performs no automatic code changes or risk suppression.
