from uuid import UUID, uuid4

import pytest
from sqlalchemy import select, text
from sqlalchemy.orm import Session
from test_foundation import API, account, client, headers, workspace
from test_phase2 import archive  # noqa: F401

from devsecops.db import context, engine
from devsecops.errors import Problem
from devsecops.pipelines.export import validate_workflow, workflow
from devsecops.pipelines.graph import Graph, Policy, enforce_graph, generate, topological
from devsecops.pipelines.models import Run
from devsecops.pipelines.runtimes import runtime_image
from devsecops.repositories.detection import analyze


def test_multi_framework_plans_and_native_workflow(archive):  # noqa: F811
    evidence = analyze(archive, ".")
    builds = [{"project_name": service["framework"], "root": service["root"], "framework": service["framework"],
               **service["commands"]} for service in evidence["services"]]
    go = next(service for service in evidence["services"] if service["language"] == "Go")
    assert go["runtime"] == "1.24.0"
    next(build for build in builds if build["root"] == go["root"])["runtime_version"] = go["runtime"]
    graph = generate(builds[0], evidence, builds)
    order = topological(graph)
    assert order[0] == "checkout"
    assert {"node", "maven", "gradle", "go", "python", "static"} <= {item.runtime for item in graph.stages}
    assert {item.runtime_image for item in graph.stages if item.runtime == "go"} == {"golang:1.24-bookworm"}
    assert all(item.dependencies == ["checkout"] for item in graph.stages if item.adapter == "test")
    assert [item.phase for item in graph.stages if item.adapter == "unavailable" and item.phase >= 4] == [8]
    github = validate_workflow(workflow(graph, Policy(), "github"), "github")
    gitlab = validate_workflow(workflow(graph, Policy(), "gitlab"), "gitlab")
    assert github["on"] == {"workflow_dispatch": {}}
    assert github["permissions"] == {"contents": "read"}
    assert gitlab["stages"] == ["ci"]
    for job in github["jobs"].values():
        assert job["steps"][0]["with"]["persist-credentials"] is False
        assert "self-hosted" in job["runs-on"]
    assert all(gitlab[key]["tags"] == ["devsecops-isolated"] for key in github["jobs"])
    with pytest.raises(Problem, match="platform-only"):
        workflow(graph, Policy(require_approval=True), "github")


def test_go_runtime_patch_uses_approved_minor_image():
    assert runtime_image("go", "go1.25.3") == "golang:1.25-bookworm"
    with pytest.raises(Problem) as error:
        runtime_image("go", "1.27.1")
    assert error.value.code == "runtime_version_unavailable"


def test_reject_cycle_unknown_dependencies_and_unapproved_commands():
    build = {"framework": "Node.js", "build": "npm run build", "test": "node --test"}
    graph = generate(build, {})
    cycle = graph.model_copy(deep=True)
    cycle.stages[1].dependencies.append("test-1")
    cycle.stages[2].dependencies.append("build-1")
    with pytest.raises(Problem, match="cycle"):
        topological(cycle)
    changed = graph.model_copy(deep=True)
    changed.stages[1].commands = ["npm run publish"]
    with pytest.raises(Problem, match="approved"):
        enforce_graph(changed, graph, Policy())
    changed = graph.model_copy(deep=True)
    changed.stages[1].dependencies = []
    with pytest.raises(Problem, match="initialization"):
        enforce_graph(changed, graph, Policy())
    invalid = Graph.model_validate(graph.model_dump())
    invalid.stages[2].dependencies = ["missing"]
    with pytest.raises(Problem, match="unknown dependency"):
        topological(invalid)


def prepared(fixture="node", build=None):
    api = client()
    _, actor = account(api, "Pipeline owner")
    organization = workspace(api, actor, "Phase 3 test")
    auth = headers(actor)
    response = api.post(organization + f"/execution-fixtures/{fixture}/import", headers=auth)
    assert response.status_code == 201, response.text
    draft = response.json()
    project = organization + "/projects/" + draft["project_id"]
    response = api.post(project + "/onboarding/detect", json={"revision": draft["revision"]}, headers=auth)
    assert response.status_code == 200, response.text
    draft = response.json()
    if build is None:
        build = {"project_name": "Node verification", "framework": "Node.js", "root": ".",
                 "build": "npm run build", "test": "node --test", "output_directory": "dist"}
    response = api.put(project + "/onboarding/build", json={"revision": draft["revision"], "configuration": build},
                       headers=auth)
    assert response.status_code == 200, response.text
    draft = response.json()
    preview = api.post(project + "/pipeline/preview", headers=auth, json={})
    assert preview.status_code == 200, preview.text
    graph = preview.json()["graph"]
    response = api.post(project + "/pipeline/versions", headers=auth, json={"revision": draft["revision"], "graph": graph})
    assert response.status_code == 201, response.text
    return api, actor, auth, project, draft, response.json()


def test_go_patch_version_can_preview_save_and_export():
    api, _, auth, project, draft, version = prepared("go", {
        "project_name": "Go runtime verification", "framework": "Go", "root": ".",
        "runtime_version": "1.24.1", "build": "go build ./...", "test": "go test ./...",
    })
    stages = [stage for stage in version["graph"]["stages"] if stage["adapter"] in {"build", "test"}]
    assert len(stages) == 2
    assert {stage["runtime_image"] for stage in stages} == {"golang:1.24-bookworm"}
    for provider in ("github", "gitlab"):
        exported = api.post(project + "/pipeline/export", headers=auth, json={
            "graph": version["graph"], "provider": provider,
        })
        assert exported.status_code == 200, exported.text
        assert "golang:1.24-bookworm" in exported.json()["text"]
    saved = api.put(project + "/onboarding/build", headers=auth, json={
        "revision": draft["revision"], "configuration": {**draft["build"], "runtime_version": "99"},
    })
    assert saved.status_code == 200, saved.text
    preview = api.post(project + "/pipeline/preview", headers=auth, json={})
    assert preview.status_code == 422, preview.text
    assert preview.json()["code"] == "runtime_version_unavailable"
    assert preview.json()["issues"][0]["field"] == "build.runtime_version"


def test_invalid_additional_runtime_identifies_the_service_configuration():
    api, _, auth, project, draft, _ = prepared("multi", {
        "project_name": "Frontend", "framework": "Node.js", "root": "frontend", "build": "npm run build",
    })
    detected = next(service for service in draft["detection"]["services"] if service["root"] != "frontend")
    service = {"project_name": detected["name"], "root": detected["root"], "runtime_version": "99"}
    preview = api.post(project + "/pipeline/preview", headers=auth, json={"services": [service]})
    assert preview.status_code == 422, preview.text
    assert preview.json()["code"] == "runtime_version_unavailable"
    assert preview.json()["issues"][0]["field"] == "services.0.runtime_version"


def test_phase3_snapshot_approval_and_tenant_scope():
    api, actor, auth, project, draft, version = prepared()
    assert api.put(project + "/pipeline/policy", headers=auth, json={"require_approval": True}).status_code == 200
    payload = {"pipeline_version_id": version["id"], "revision": draft["revision"], "environment_revision": 0,
               "skip_variables": True, "environment": "testing", "request_id": str(uuid4())}
    first = api.post(project + "/executions", json=payload, headers=auth)
    assert first.status_code == 201, first.text
    assert first.json()["status"] == "waiting_for_approval"
    duplicate = api.post(project + "/executions", json=payload, headers=auth)
    assert duplicate.json()["id"] == first.json()["id"]
    assert api.post(project + "/executions", json={**payload, "environment": "preview"}, headers=auth).status_code == 409
    run_id = first.json()["id"]
    execution = project + "/executions/" + run_id
    assert first.json()["source"]["commit_sha"] == draft["repository"]["commit_sha"]
    assert api.get(project + "/configuration-versions").json()["items"][0]["id"] == first.json()["configuration_id"]
    outsider = client()
    _, stranger = account(outsider, "Separate tenancy")
    other = workspace(outsider, stranger)
    assert outsider.get(execution).status_code == 404
    assert outsider.get(other + "/projects/" + draft["project_id"] + "/executions/" + run_id).status_code == 404
    assert outsider.get(execution + "/artifacts/" + str(uuid4())).status_code == 404
    with Session(engine()) as db, db.begin():
        context(db, actor=UUID(stranger["id"]), organization=UUID(other.removeprefix(API + "/organizations/")))
        assert db.scalar(select(Run).where(Run.id == UUID(run_id))) is None
    actor_id = UUID(actor["id"])
    org_id = UUID(project.split("/")[4])
    with Session(engine()) as db, db.begin():
        context(db, actor=actor_id, organization=org_id)
        assert db.scalar(select(Run.id).where(Run.id == UUID(run_id))) == UUID(run_id)
        assert db.scalar(text("SELECT count(*) FROM pg_class WHERE relname IN "
                              "('pipeline_runs','stage_runs','execution_artifacts','execution_secret_leases') "
                              "AND relrowsecurity AND relforcerowsecurity")) == 4
    cancel = api.post(execution + "/cancel", headers=auth, json={"request_id": str(uuid4())})
    assert cancel.status_code == 200 and cancel.json()["status"] == "canceled", cancel.text
    assert all(item["status"] == "canceled" for item in api.get(execution).json()["stages"])


def test_policy_blocks_unavailable_security_and_missing_required_value():
    api, _, auth, project, draft, version = prepared()
    variable = api.put(project + "/environments/testing/variables/APP_REQUIRED", headers=auth, json={
        "name": "APP_REQUIRED", "revision": 0, "required": True, "sensitive": True,
    })
    assert variable.status_code == 200, variable.text
    payload = {"pipeline_version_id": version["id"], "revision": draft["revision"], "environment_revision": 1,
               "skip_variables": False, "environment": "testing", "request_id": str(uuid4())}
    missing = api.post(project + "/executions", json=payload, headers=auth)
    assert missing.status_code == 422, missing.text
    assert missing.json()["code"] == "required_variable_missing"
    assert api.put(project + "/pipeline/policy", headers=auth, json={"require_source_security": True}).status_code == 200
    payload.update(environment="preview", environment_revision=0, skip_variables=True)
    blocked = api.post(project + "/executions", json=payload, headers=auth)
    assert blocked.status_code == 201, blocked.text
    assert blocked.json()["status"] == "blocked"
    stages = api.get(project + "/executions/" + blocked.json()["id"]).json()["stages"]
    assert next(item for item in stages if item["key"] == "phase-4")["status"] == "skipped"


def test_expired_worker_and_secret_leases_are_fenced_and_reconciled(monkeypatch):
    import os
    import time
    from datetime import timedelta
    from secrets import token_urlsafe

    from fastapi.testclient import TestClient
    from sqlalchemy import create_engine

    from devsecops.db import database
    from devsecops.pipelines import worker_api
    from devsecops.pipelines.models import Attempt, SecretLease, StageRun, Worker
    from devsecops.pipelines.state import now, scope_for
    from devsecops.security import digest

    address = os.getenv("TEST_EXECUTOR_DATABASE_URL")
    if not address:
        pytest.skip("The Compose PostgreSQL worker-broker role is required.")
    executor = create_engine(address, hide_parameters=True)

    def transaction():
        with Session(executor, expire_on_commit=False) as db, db.begin():
            yield db

    monkeypatch.setitem(worker_api.app.dependency_overrides, database, transaction)
    api, actor, auth, project, draft, version = prepared()
    assert api.put(project + "/pipeline/policy", headers=auth, json={"require_approval": True}).status_code == 200
    pending = api.post(project + "/executions", headers=auth, json={
        "pipeline_version_id": version["id"], "revision": draft["revision"], "environment_revision": 0,
        "skip_variables": True, "environment": "testing", "request_id": str(uuid4()),
    })
    assert pending.status_code == 201, pending.text
    run_id = UUID(pending.json()["id"])
    session_token, attempt_token = token_urlsafe(32), token_urlsafe(32)
    worker_id = uuid4()
    with Session(executor) as db, db.begin():
        worker = Worker(id=worker_id, identity="recovery-verification", profile="trusted-fixture",
                        expires_at=now() + timedelta(hours=1), token_digest=digest(session_token), last_seen_at=now())
        db.add(worker)
        run = db.get(Run, run_id)
        stage = db.scalar(select(StageRun).where(StageRun.run_id == run.id, StageRun.key == "checkout"))
        run.status, run.approved_by = "running", UUID(actor["id"])
        stage.status, stage.attempt_count = "running", 1
        db.flush()
        attempt = Attempt(**scope_for(run), stage_id=stage.id, worker_id=worker.id, status="running",
                          number=1, lease_digest=digest(attempt_token), lease_until=now() - timedelta(seconds=1),
                          next_log=0)
        db.add(attempt)
        db.flush()
        body = {"worker_id": str(worker.id), "attempt_id": str(attempt.id), "token": attempt_token}
        db.add(SecretLease(**scope_for(run), stage_id=stage.id, attempt_id=attempt.id, audience=worker.id,
                           environment_id=run.environment_id, configuration_id=run.configuration_id, purpose="runtime",
                           versions=[], expires_at=now() - timedelta(seconds=1)))
    broker = TestClient(worker_api.app)
    authorized = {"Authorization": "Bearer " + session_token}
    assert broker.post("/worker/v1/variables", json=body, headers=authorized).json()["code"] == "lease_closed"
    assert broker.post("/worker/v1/variables", json={**body, "token": token_urlsafe(32)}, headers=authorized).status_code == 404
    assert broker.post("/worker/v1/heartbeat", json=body).status_code == 401
    for _ in range(12):
        with Session(executor) as db, db.begin():
            worker_api._reconcile(db)
            attempt = db.get(Attempt, UUID(body["attempt_id"]))
            recovered = attempt.status == "failed" and "expired" in (attempt.reason or "")
        if recovered:
            break
        time.sleep(.2)
    assert recovered
    detail = api.get(project + "/executions/" + str(run_id)).json()
    assert next(stage for stage in detail["stages"] if stage["key"] == "checkout")["status"] == "failed"
    executor.dispose()
