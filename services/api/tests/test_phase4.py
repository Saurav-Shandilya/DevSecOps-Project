import json
import os
from datetime import timedelta
from secrets import token_urlsafe
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session
from test_foundation import account, client, workspace
from test_phase3 import prepared

from devsecops.db import database
from devsecops.errors import Problem
from devsecops.pipelines import worker_api
from devsecops.pipelines.graph import Policy, enforce_graph, generate
from devsecops.pipelines.models import Attempt, Run, StageRun, Worker
from devsecops.pipelines.state import now, scope_for
from devsecops.scanning.ingest import ScanOutput, record
from devsecops.scanning.parsers import InvalidReport, fingerprint, parse
from devsecops.security import digest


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
    with pytest.raises(InvalidReport):
        parse("gitleaks", [{}])
    with pytest.raises(InvalidReport):
        parse("grype", {"matches": None})
    assert parse("gitleaks", []) == ([], [], False)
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
               "skip_variables": True, "environment": "production", "request_id": str(uuid4())}
    start = api.post(project + "/executions", headers=auth, json=payload)
    assert start.status_code == 201, start.text
    assert start.json()["status"] == "blocked"
    outsider = client()
    _, outside_user = account(outsider, "Out-of-scope security reviewer")
    own = workspace(outsider, outside_user)
    assert outsider.get(policies).status_code == 404
    assert outsider.get(org + "/security/findings").status_code == 404
    assert outsider.get(own + "/security/findings").json()["items"] == []


def test_production_packaging_checks_persisted_critical_findings(monkeypatch):
    address = os.getenv("TEST_EXECUTOR_DATABASE_URL")
    if not address:
        pytest.skip("The Compose PostgreSQL worker-broker role is required.")
    executor = create_engine(address, hide_parameters=True)

    def transaction():
        with Session(executor, expire_on_commit=False) as db, db.begin():
            yield db

    monkeypatch.setitem(worker_api.app.dependency_overrides, database, transaction)
    api, actor, auth, project, draft, version = prepared("security", {
        "project_name": "Security verification", "framework": "Python", "root": ".",
        "build": "python -m compileall -q .", "test": "python -m unittest -v",
    })
    assert api.put(project + "/pipeline/policy", headers=auth, json={"require_approval": True}).status_code == 200
    started = api.post(project + "/executions", headers=auth, json={
        "pipeline_version_id": version["id"], "revision": draft["revision"], "environment_revision": 0,
        "skip_variables": True, "environment": "production", "request_id": str(uuid4()),
    })
    assert started.status_code == 201, started.text
    assert started.json()["status"] == "waiting_for_approval"
    run_id = UUID(started.json()["id"])
    session_token, attempt_token = token_urlsafe(32), token_urlsafe(32)
    scan = {"VulnerabilityID": "CVE-2000-12345", "Severity": "CRITICAL", "PkgName": "example",
            "InstalledVersion": "1.0.0", "FixedVersion": "1.0.1"}
    raw = json.dumps({"Results": [{"Target": path, "Vulnerabilities": [scan]}
                                  for path in ("first/package-lock.json", "second/package-lock.json")]})
    with Session(executor) as db, db.begin():
        worker = Worker(identity="policy-verification", profile="trusted-fixture",
                        expires_at=now() + timedelta(hours=1), token_digest=digest(session_token), last_seen_at=now())
        db.add(worker)
        db.flush()
        run = db.get(Run, run_id)
        scanner_stage = db.scalar(select(StageRun).where(StageRun.run_id == run_id, StageRun.key == "scan-trivy"))
        prior = Attempt(**scope_for(run), stage_id=scanner_stage.id, worker_id=worker.id, status="succeeded", number=1,
                        lease_digest=digest(token_urlsafe(32)), lease_until=now(), next_log=0)
        db.add(prior)
        db.flush()
        report = record(db, run, scanner_stage, prior, ScanOutput(
            scanner="trivy", status="completed", version="1.0.0", ruleset="fixture", image_digest="sha256:" + "1" * 64,
            database_updated_at=now(), report=raw,
        ))
        report_id = str(report.id)
        worker_id = str(worker.id)

    org = project.split("/projects/")[0]
    findings = api.get(org + "/security/findings", params={"severity": "critical", "scanner": "trivy"}).json()["items"]
    assert len(findings) == 1
    finding_id = findings[0]["id"]
    detail = api.get(org + "/security/findings/" + finding_id).json()
    evidence = detail["observations"][0]["evidence"]
    assert evidence["file"] == "first/package-lock.json"
    assert evidence["additional_occurrences"][0]["file"] == "second/package-lock.json"
    exported = api.get(org + "/security/reports/" + report_id + "/download").json()
    assert exported["counts"] == {"critical": 1} and exported["findings"][0]["additional_occurrences"]
    outsider = client()
    _, outside_user = account(outsider, "Separate security tenant")
    outside_workspace = workspace(outsider, outside_user)
    outside_report = outside_workspace + "/security/reports/" + report_id
    assert outsider.get(outside_report).status_code == 404
    assert outsider.get(outside_report + "/download").status_code == 404
    reviewed = api.post(project + "/security/findings/" + finding_id + "/review", headers=auth,
                        json={"action": "suppress"})
    assert reviewed.status_code == 200 and reviewed.json()["triage_state"] == "in_review"

    with Session(executor) as db, db.begin():
        run = db.get(Run, run_id)
        stages = {stage.key: stage for stage in db.scalars(select(StageRun).where(StageRun.run_id == run_id))}
        run.status, run.approved_by = "running", UUID(actor["id"])
        for stage in stages.values():
            stage.status = "succeeded" if stage.key != "release" else "running"
        package = stages["release"]
        package.attempt_count = 1
        db.flush()
        attempt = Attempt(**scope_for(run), stage_id=package.id, worker_id=UUID(worker_id), status="running", number=1,
                          lease_digest=digest(attempt_token), lease_until=now() + timedelta(minutes=2), next_log=0)
        db.add(attempt)
        db.flush()
        attempt_id = str(attempt.id)

    broker = TestClient(worker_api.app)
    finished = broker.post("/worker/v1/finish", headers={"Authorization": "Bearer " + session_token}, json={
        "worker_id": worker_id, "attempt_id": attempt_id, "token": attempt_token, "outcome": "succeeded",
    })
    assert finished.status_code == 200, finished.text
    assert finished.json()["status"] == "blocked"
    result = api.get(project + "/executions/" + str(run_id)).json()
    assert result["status"] == "blocked"
    package = next(stage for stage in result["stages"] if stage["key"] == "release")
    assert package["failure"] == "An unresolved critical finding blocked production packaging."
    assert not api.get(project + "/executions/" + str(run_id) + "/results").json()["artifacts"]
    executor.dispose()
