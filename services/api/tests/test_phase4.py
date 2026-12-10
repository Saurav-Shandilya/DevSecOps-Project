from uuid import uuid4

import pytest
from test_foundation import account, client, workspace
from test_phase3 import prepared

from devsecops.errors import Problem
from devsecops.pipelines.graph import Policy, enforce_graph, generate
from devsecops.scanning.parsers import InvalidReport, fingerprint, parse


def test_selection_uses_language_and_protects_required_scan():
    build = {"framework": "FastAPI", "build": "python -m compileall ."}
    evidence = {"languages": ["Python", "Go"], "manifests": ["pyproject.toml"], "dockerfiles": ["Dockerfile"]}
    base = generate(build, evidence)
    scans = {stage.scanner: stage for stage in base.stages if stage.adapter == "scan"}
    assert set(scans) == {"semgrep", "bandit", "gosec", "gitleaks", "trivy", "grype", "hadolint", "syft", "trivy-image", "grype-image", "zap"}
    assert all(stage.dependencies == ["checkout"] and stage.selection_reason for stage in scans.values())
    graph = base.model_copy(deep=True)
    graph.stages = [stage for stage in graph.stages if stage.scanner != "bandit"]
    enforce_graph(graph, base, Policy())
    with pytest.raises(Problem, match="Keep the planned"):
        enforce_graph(graph, base, Policy(required_scanners=["bandit"]))
    scans["semgrep"].commands.append("arbitrary")
    from pydantic import ValidationError

    from devsecops.pipelines.graph import Graph
    with pytest.raises(ValidationError, match="cannot run arbitrary"):
        Graph.model_validate(base.model_dump())


def test_normalized_reports_redact_raw_values_and_source_lines():
    marker = "unpublished-synthetic-value"
    found, components, partial = parse("gitleaks", [{"RuleID": "fixture-rule", "File": "/workspace/demo.txt",
                                                       "StartLine": 3, "Secret": marker, "Match": marker}])
    assert len(found) == 1 and not components and not partial
    assert found[0]["file"] == "demo.txt" and found[0]["line"] == 3
    assert marker not in str(found)
    findings, _, _ = parse("semgrep", {"results": [{
        "check_id": "devsecops.example", "path": "/workspace/app.py", "start": {"line": 4},
        "extra": {"severity": "ERROR", "lines": marker, "metadata": {"cwe": ["CWE-78"]}},
    }]})
    assert findings[0]["severity"] == "high" and findings[0]["cwe"] == ["CWE-78"]
    assert marker not in str(findings)
    with pytest.raises(InvalidReport):
        parse("bandit", {"results": [], "errors": [{"error": marker}]})
    with pytest.raises(InvalidReport):
        parse("trivy", {"message": "missing database"})
    assert parse("syft", {"bomFormat": "CycloneDX", "components": [
        {"name": "example", "type": "library", "version": "1.0.0", "purl": "pkg:npm/example@1.0.0"},
    ]})[1][0]["purl"] == "pkg:npm/example@1.0.0"


def test_dependency_fingerprints_correlate_cross_scanner_advisories():
    trivy, _, _ = parse("trivy", {"Results": [{"Target": "package-lock.json", "Vulnerabilities": [{
        "VulnerabilityID": "CVE-2000-12345", "Severity": "HIGH", "PkgName": "example",
        "InstalledVersion": "1.0.0", "FixedVersion": "1.0.1", "PkgIdentifier": {"PURL": "pkg:npm/example@1.0.0"},
    }]}]})
    grype, _, _ = parse("grype", {"matches": [{
        "vulnerability": {"id": "GHSA-xxxx-yyyy-zzzz", "severity": "Medium", "fix": {"versions": ["1.0.1"]}},
        "relatedVulnerabilities": [{"id": "CVE-2000-12345"}],
        "artifact": {"name": "example", "version": "1.0.0", "purl": "pkg:npm/example@1.0.0?some=qualifier"},
    }]})
    assert fingerprint(trivy[0]) == fingerprint(grype[0])
    assert set(grype[0]["advisories"]) == {"CVE-2000-12345", "GHSA-XXXX-YYYY-ZZZZ"}


def test_workspace_requirement_persists_and_blocks_legacy_run():
    api, _, auth, project, draft, version = prepared()
    org = project.split("/projects/")[0]
    policies = org + "/security/policy"
    update = {"revision": 0, "required_scanners": ["bandit"], "severity_threshold": "high"}
    response = api.put(policies, headers=auth, json=update)
    assert response.status_code == 200, response.text
    assert response.json()["revision"] == 1
    assert api.put(policies, headers=auth, json=update).status_code == 409
    attempted_override = api.put(project + "/pipeline/policy", headers=auth, json={"severity_threshold": "critical"})
    assert attempted_override.json()["policy"]["required_scanners"] == ["bandit"]
    assert attempted_override.json()["policy"]["severity_threshold"] == "high"
    payload = {"pipeline_version_id": version["id"], "revision": draft["revision"], "environment_revision": 0,
               "skip_variables": True, "environment": "testing", "request_id": str(uuid4())}
    start = api.post(project + "/executions", headers=auth, json=payload)
    assert start.status_code == 201, start.text
    assert start.json()["status"] == "blocked"
    outsider = client()
    _, outside_user = account(outsider, "Out-of-scope security reviewer")
    own = workspace(outsider, outside_user)
    assert outsider.get(policies).status_code == 404
    assert outsider.get(org + "/security/findings").status_code == 404
    assert outsider.get(own + "/security/findings").json()["items"] == []
