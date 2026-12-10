"""Exercise real Phase 4 scanners through the HTTPS broker and browser API."""

import argparse
import hashlib
import json
import re
import shutil
import sys
import uuid
from pathlib import Path

from fixture_traffic import capture

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "phase3"))
from verify_execution import API  # noqa: E402


def main(destination: Path, catalog: Path | None, image: Path | None, har_catalog: Path | None):
    api = API("https://localhost:8443", "infra/nginx/certs/localhost.crt")
    draft = api.request(api.root + "/execution-fixtures/security/import", {}, expected=201)
    project = api.root + "/projects/" + draft["project_id"]
    if catalog and image:
        commit = draft["repository"]["commit_sha"]
        digest = hashlib.sha256(image.read_bytes()).hexdigest()
        storage = catalog / "blobs"
        storage.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(image, storage / (digest + ".tar"))
        binding = catalog / api.root.rsplit("/", 1)[1] / draft["project_id"]
        binding.mkdir(parents=True, exist_ok=True)
        (binding / (commit + ".json")).write_text(json.dumps({
            "commit_sha": commit, "sha256": digest, "format": "docker-archive",
        }))
    if har_catalog:
        commit = draft["repository"]["commit_sha"]
        har = capture()
        har_digest = hashlib.sha256(har).hexdigest()
        directory = har_catalog / "blobs"
        directory.mkdir(parents=True, exist_ok=True)
        (directory / (har_digest + ".har")).write_bytes(har)
        binding = har_catalog / api.root.rsplit("/", 1)[1] / draft["project_id"]
        binding.mkdir(parents=True, exist_ok=True)
        (binding / (commit + ".json")).write_text(json.dumps({
            "commit_sha": commit, "sha256": har_digest, "format": "har",
        }))
    draft = api.request(project + "/onboarding/detect", {"revision": draft["revision"]})
    graph_inputs = {"project_name": "Synthetic security coverage", "framework": "Python", "root": ".",
                    "build": "python -m compileall -q .", "test": "python -m unittest -v"}
    draft = api.request(project + "/onboarding/build", {"revision": draft["revision"], "configuration": graph_inputs},
                        method="PUT")
    graph = api.request(project + "/pipeline/preview", {})["graph"]
    path = api.start(project, draft, [], graph)
    run = api.wait(path, {"succeeded"})
    records = api.request(path + "/security")["items"]
    reports = {row["scanner"]: api.request(api.root + "/security/reports/" + row["id"]) for row in records}
    for name, report in reports.items():
        print(name, report["status"], report["version"], report["counts"], report["detail"] or "", flush=True)
    destination.mkdir(parents=True, exist_ok=True)
    (destination / "report-status.json").write_text(json.dumps({
        name: {key: entry[key] for key in (
            "id", "status", "version", "detail", "database_updated_at", "subject_digest", "report_digest",
        )}
        for name, entry in reports.items()
    }, indent=2) + "\n")
    expected = {"gitleaks", "bandit", "semgrep", "gosec", "hadolint", "syft", "trivy", "grype"}
    if catalog and image:
        expected.update(("trivy-image", "grype-image"))
        for tool in ("trivy-image", "grype-image"):
            assert reports[tool]["subject_digest"] == "sha256:" + digest
    if har_catalog:
        expected.add("zap")
        assert reports["zap"]["subject_digest"] == "sha256:" + har_digest
    for scanner in expected:
        entry = reports[scanner]
        assert entry["status"] == "completed", (scanner, entry["detail"])
        assert entry["version"] and re.fullmatch(r"[a-f0-9]{64}", entry["report_digest"])
    if har_catalog:
        assert reports["zap"]["findings"], "The private fixture should produce passive header observations."
    assert reports["gitleaks"]["counts"]["high"] > 0
    assert reports["hadolint"]["findings"]
    assert reports["bandit"]["findings"]
    assert reports["semgrep"]["findings"]
    assert reports["syft"]["components"]
    assert "PHASE4_DEMO_MARKER_" not in json.dumps(reports)
    findings = api.request(api.root + "/security/findings?limit=100")
    summary = api.request(api.root + "/security/overview")
    assert summary["total"] == len(findings["items"]) and summary["total"] > 0
    outsider = API("https://localhost:8443", "infra/nginx/certs/localhost.crt")
    for row in records:
        path_to_report = api.root + "/security/reports/" + row["id"]
        assert outsider.request(path_to_report, expected=404)["code"] == "workspace_not_found"
        assert outsider.request(path_to_report + "/download", expected=404)["code"] == "workspace_not_found"
    report = next(iter(reports.values()))
    blob = api.request(api.root + "/security/reports/" + report["id"] + "/download")
    assert blob["report_digest"] == report["report_digest"]
    evidence = {"run_id": run["id"], "commit_sha": run["source"]["commit_sha"], "reports": reports,
                "workspace_counts": summary, "cross_tenant_reports_and_downloads_denied": 2 * len(records)}
    (destination / "security-execution.json").write_text(json.dumps(evidence, indent=2) + "\n")
    scanner_id = "gitleaks"
    reason = "severity threshold"
    policy = {"revision": 0, "severity_threshold": "high"}
    if not catalog or not har_catalog:
        scanner_id = "trivy-image" if not catalog else "zap"
        reason = "approved immutable scan target is unavailable"
        policy.pop("severity_threshold")
    api.request(api.root + "/security/policy", {**policy, "required_scanners": [scanner_id]}, method="PUT")
    rerun = api.request(path + "/rerun", {"request_id": str(uuid.uuid4())})
    verification = api.wait(project + "/executions/" + rerun["id"], {"blocked"})
    scanner = next(row for row in verification["stages"] if row["key"] == "scan-" + scanner_id)
    release = next(row for row in verification["stages"] if row["key"] == "release")
    assert scanner["status"] == "blocked" and reason in scanner["failure"]
    assert release["status"] == "blocked"
    policy_check = {"run_id": rerun["id"], "pinned_commit": verification["source"]["commit_sha"],
                    "scanner": scanner, "packaging": release, "status": verification["status"]}
    (destination / "policy-block.json").write_text(json.dumps(policy_check, indent=2) + "\n")
    print(f"Workspace policy blocked {scanner_id} and packaging. {scanner['failure']}", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--destination", type=Path, required=True)
    parser.add_argument("--oci-catalog", type=Path)
    parser.add_argument("--fixture-image", type=Path)
    parser.add_argument("--har-catalog", type=Path)
    args = parser.parse_args()
    if bool(args.oci_catalog) != bool(args.fixture_image):
        parser.error("Provide both OCI catalog and fixture image paths.")
    main(args.destination, args.oci_catalog, args.fixture_image, args.har_catalog)
