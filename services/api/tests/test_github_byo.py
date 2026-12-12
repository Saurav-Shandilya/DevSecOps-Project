"""Provider contract and PostgreSQL checks for the GitHub and model migration."""

import asyncio
import io
import os
import shutil
import zipfile
from types import SimpleNamespace
from uuid import uuid4

import pytest
from sqlalchemy import create_engine, select, text
from sqlalchemy.orm import Session
from test_foundation import account, client, headers, workspace
from test_phase2 import SHA, archive, fixture_source, import_project  # noqa: F401
from test_phase3 import prepared

from devsecops.agents import catalog
from devsecops.agents.contracts import Profile
from devsecops.agents.providers import ProviderError, approved_address, endpoint, request_body
from devsecops.db import context, engine
from devsecops.errors import Problem
from devsecops.pipelines import github_api, github_reconcile
from devsecops.pipelines.export import validate_workflow
from devsecops.pipelines.github_reconcile import archive_member, junit_summary
from devsecops.pipelines.github_workflow import Runner, lint, render
from devsecops.pipelines.graph import Policy, generate
from devsecops.repositories.github_actions import blob_sha
from devsecops.repositories.models import VariableVersion


def test_managed_yaml_is_executable_and_linted():
    graph = generate({"framework": "FastAPI", "install": "pip install -r requirements.txt", "build": "python -m compileall .",
                      "test": "pytest", "output_directory": "dist"},
                     {"languages": ["Python"], "manifests": ["requirements.txt"]})
    raw, unavailable = render(graph, Policy(), "main", Runner())
    parsed = validate_workflow(raw, "github")
    assert set(parsed["on"]) == {"workflow_dispatch", "push", "pull_request"}
    assert parsed["jobs"]["checkout"]["runs-on"] == "ubuntu-24.04"
    assert {"scan-semgrep", "scan-bandit", "scan-gitleaks", "scan-trivy", "scan-grype", "scan-syft", "release"} <= set(parsed["jobs"])
    assert "deploy" in unavailable and "deploy" not in parsed["jobs"]
    assert all(len(step["uses"].split("@")[-1]) == 40 for job in parsed["jobs"].values()
               for step in job["steps"] if "uses" in step)
    self_hosted, _ = render(graph, Policy(), "main", Runner(kind="self-hosted", group="Isolated CI"))
    assert "pull_request" not in validate_workflow(self_hosted, "github")["on"]
    with pytest.raises(Problem, match="authorization boundary"):
        render(graph, Policy(require_approval=True), "main", Runner())
    if not shutil.which("actionlint"):
        pytest.skip("actionlint is absent from this test runtime")
    lint(raw)
    lint(self_hosted)


def test_github_workflow_approval_variable_delivery_and_tenant_scope(fixture_source, monkeypatch):  # noqa: F811
    if not shutil.which("actionlint"):
        pytest.skip("actionlint is absent from this test runtime")
    api = client()
    _, owner = account(api, "Managed GitHub owner")
    org = workspace(api, owner)
    auth = headers(owner)
    connection = api.post(org + "/connections", headers=auth, json={"provider": "github", "label": "Contract installation",
                          "app_id": "12", "installation_id": "34", "private_key": str(uuid4())}).json()["id"]
    project, draft = import_project(api, owner, org, connection)
    assert draft["repository"]["execution_provider"] == "github-actions"
    detected = api.post(project + "/onboarding/detect", headers=auth, json={"revision": draft["revision"]}).json()
    build = {"project_name": "GitHub contract", "framework": "FastAPI", "root": "api", "test": "pytest"}
    saved = api.put(project + "/onboarding/build", headers=auth,
                    json={"revision": detected["revision"], "configuration": build}).json()
    graph = api.post(project + "/pipeline/preview", headers=auth, json={}).json()["graph"]
    version = api.post(project + "/pipeline/versions", headers=auth,
                       json={"revision": saved["revision"], "graph": graph}).json()["id"]
    operations = []
    remote = {"commit": SHA, "blob": "e" * 40}

    def provider(db, scope, repo, op, **kw):
        operations.append(op)
        if op == "inspect":
            return remote
        if op == "sync":
            assert kw["commit"] == SHA and kw["blob"] == "e" * 40
            remote["blob"] = blob_sha(kw["workflow"].encode())
            return {"status": "merge_required", "pull_request": 123}
        assert op == "variable" and kw["environment"] == "testing" and kw["variable_kind"] == "secret"
        assert kw["variable"]["binding"]["organization_id"] == str(scope.id)
        return {"status": "synchronized"}

    monkeypatch.setattr(github_api, "source", provider)
    path = project + "/pipeline/github"
    created = api.post(path + "/workflows", headers=auth, json={"pipeline_version_id": version})
    assert created.status_code == 201, created.text
    review = created.json()
    sync = path + f"/workflows/{review['id']}/synchronize"
    assert api.post(sync, headers=auth, json={"digest": review["digest"]}).status_code == 409
    assert operations == ["inspect"]
    body = {"digest": review["digest"], "replace_existing": True}
    assert api.post(sync, headers=auth, json=body).json()["sync"]["status"] == "merge_required"
    assert api.post(sync, headers=auth, json=body).status_code == 200
    assert operations.count("sync") == 1
    queued = api.post(project + "/executions", headers=auth, json={"pipeline_version_id": version,
                      "github_workflow_id": review["id"], "request_id": str(uuid4()), "revision": saved["revision"],
                      "environment": "testing", "environment_revision": 0, "skip_variables": True})
    assert queued.status_code == 201, queued.text
    run_id = queued.json()["id"]
    assert queued.json()["source"]["execution_provider"] == "github-actions"
    if executor_dsn := os.getenv("TEST_EXECUTOR_DATABASE_URL"):
        executor = create_engine(executor_dsn, hide_parameters=True)
        monkeypatch.setattr(github_reconcile, "engine", lambda: executor)
        responses = []

        def actions(service, endpoint, request, **kwargs):
            op = request["operation"]
            responses.append(op)
            assert kwargs["identity"] == "EXECUTION_SOURCE_TOKEN" and request["repository_id"] == 450
            if op == "dispatch":
                return {"run_id": 374692}
            if op == "run":
                return {"id": 374692, "head_sha": SHA, "head_branch": "main", "blob": remote["blob"],
                        "run_attempt": 1, "jobs": [], "status": "completed", "conclusion": "success",
                        "run_started_at": "2026-12-12T18:00:00Z", "updated_at": "2026-12-12T18:01:00Z"}
            assert op == "artifacts"
            return {"items": []}

        monkeypatch.setattr(github_reconcile, "call", actions)
        monkeypatch.setattr(github_reconcile, "claim", lambda: (run_id, True, None))
        assert github_reconcile.tick()
        monkeypatch.setattr(github_reconcile, "claim", lambda: (run_id, False, None))
        assert github_reconcile.tick()
        assert responses == ["dispatch", "run", "artifacts"]
        result = api.get(project + f"/executions/{run_id}").json()
        assert result["github"]["run_id"] == 374692 and result["github"]["attempt"] == 1
        assert result["status"] == "blocked"
        assert any(item["kind"] == "github.dispatch_submitted" for item in api.get(
            project + f"/executions/{run_id}/events").json()["items"])
        with executor.connect() as connection:
            assert connection.scalar(text("SELECT next_poll_at IS NULL FROM github_executions WHERE run_id = :run"),
                                     {"run": run_id}) is True
        executor.dispose()
    name = "CONTRACT_VARIABLE"
    marker = str(uuid4())
    value = api.put(project + f"/environments/testing/variables/{name}", headers=auth,
                    json={"name": name, "revision": 0, "sensitive": True, "value": marker}).json()["items"][0]
    assert marker not in str(value)
    body = {"version_id": value["version_id"], "destination": "environment"}
    assert api.post(path + "/variables/development", headers=auth, json=body).status_code == 409
    assert api.post(path + "/variables/testing", headers=auth, json=body).status_code == 200
    assert api.post(path + "/variables/testing", headers=auth, json=body).status_code == 200
    assert operations.count("variable") == 1
    with Session(engine()) as db, db.begin():
        context(db, actor=owner["id"], organization=org.split("/")[-1])
        encrypted = db.scalar(select(VariableVersion.encrypted_value).where(VariableVersion.id == value["version_id"]))
        assert marker not in str(encrypted)
    outsider = client()
    _, other = account(outsider, "Separate GitHub tenant")
    workspace(outsider, other)
    assert outsider.get(path + "/workflows").status_code == 404


def test_provider_catalog_rotation_routing_and_hosted_policy(monkeypatch):
    api, actor, auth, project, _, _ = prepared()
    org = project.split("/projects/")[0]
    path = org + "/ai"
    marker = str(uuid4())

    async def probe(*args, **kwargs):
        return {"status": "available", "models": ["synthetic-chat"], "capabilities": ["structured-json"]}

    monkeypatch.setattr(catalog, "call_gateway", probe)
    for provider, label in [("ollama", "Local"), ("openai", "Hosted")]:
        response = api.post(path + "/providers", headers=auth, json={"label": label, "api_key": marker,
            "profile": {"enabled": True, "provider": provider, "model": "synthetic-chat",
                        "external_evidence": provider != "ollama"}})
        assert response.status_code == 201, response.text
        assert response.json()["has_key"] and marker not in response.text
        assert api.post(path + f"/providers/{response.json()['id']}/probe", headers=auth).status_code == 200
    listed = api.get(path + "/providers").json()
    local, hosted = [item["id"] for item in listed["items"]]
    route = {"revision": listed["revision"], "default": local, "fallback": hosted,
             "overrides": {"build": {"provider_id": local, "temperature": 0.3}}}
    save = api.put(path + "/routing", headers=auth, json=route)
    assert save.status_code == 200, save.text
    assert save.json()["routing"]["overrides"]["build"]["temperature"] == 0.3
    assert marker not in api.get(path + "/settings").text
    assert api.get(path + "/usage").status_code == 200
    assert api.get(project + "/ai/sharing").json() == {"allow_external": False}
    assert api.put(project + "/ai/sharing", headers=auth, json={"allow_external": True}).status_code == 200
    other = client()
    _, outsider = account(other, "Separate provider tenant")
    separate = workspace(other, outsider)
    assert other.get(path + "/providers").status_code == 404
    assert other.post(separate + f"/ai/providers/{hosted}/probe", headers=headers(outsider)).status_code == 404
    assert api.delete(path + f"/providers/{local}", headers=headers(actor)).status_code == 409


def test_network_and_artifact_bounds(monkeypatch):
    monkeypatch.setenv("AI_LOCAL_MODEL_ORIGINS", "http://studio:1234")
    assert endpoint(Profile(provider="lm-studio", endpoint="http://studio:1234/v1")) == "http://studio:1234/v1"
    assert not any(approved_address(ip, True) for ip in ("169.254.169.254", "::ffff:169.254.169.254", "fd00:ec2::254"))
    assert not approved_address("10.1.2.3", False)
    with pytest.raises(ProviderError, match="provider_endpoint_denied"):
        endpoint(Profile(provider="openai", endpoint="https://api.openai.com/v1/anything"))
    assert request_body(Profile(provider="deepseek"), "fixture", "input", {})[0] == "/chat/completions"
    report = b'<testsuite><testcase name="a"/><testcase name="b"><failure/></testcase></testsuite>'
    raw = io.BytesIO()
    with zipfile.ZipFile(raw, "w") as bundle:
        bundle.writestr("report.xml", report)
    assert junit_summary(archive_member(raw.getvalue(), "report.xml"))["failed"] == 1
    with pytest.raises(ValueError):
        archive_member(raw.getvalue(), "../report.xml")


def test_explicit_fallback_cannot_bypass_project_sharing(monkeypatch):
    from devsecops.agents import orchestrator

    calls = []
    local, hosted = Profile(enabled=True), Profile(provider="openai", enabled=True, external_evidence=True)
    cfg = SimpleNamespace(routing={"fallback": "hosted"})
    monkeypatch.setattr(orchestrator, "resolve", lambda *a, fallback=False: (hosted, None, "hosted") if fallback
                        else (local, None, "local"))

    async def submit(job, cfg, profile, credential, provider_id, *args):
        calls.append(provider_id)
        if provider_id == "local":
            raise Problem(502, "provider_unavailable", "Synthetic unavailable provider.")
        raise Problem(403, "model_project_sharing_denied", "Synthetic restricted project.")

    monkeypatch.setattr(orchestrator, "request_model", submit)
    with pytest.raises(Problem, match="restricted project"):
        asyncio.run(orchestrator.ask(None, cfg, local, "build", "fixture", {}))
    assert calls == ["local", "hosted"]


def test_github_sealed_box_decrypts_only_with_destination_key(monkeypatch):
    from secrets import token_bytes, token_urlsafe

    from nacl.public import PrivateKey, SealedBox
    from pydantic import SecretStr

    from devsecops.repositories import vault

    monkeypatch.setenv("VAULT_MASTER_KEY", token_bytes(32).hex())
    monkeypatch.setattr(vault, "require_service", lambda *_: None)
    vault.wrapping_key.cache_clear()
    try:
        marker = token_urlsafe(32)
        binding = vault.Binding(purpose="variable", organization_id=uuid4(), project_id=uuid4(), environment_id=uuid4(),
                                subject_id=uuid4(), value_id=uuid4())
        sealed = vault.seal(vault.SealItem(binding=binding, value=SecretStr(marker)))
        remote_key = PrivateKey.generate()
        value = vault.github_variable(vault.GitHubValue(binding=binding, envelope=sealed,
                                     public_key=vault.encode(bytes(remote_key.public_key))), None)
        assert marker not in str(value)
        assert SealedBox(remote_key).decrypt(vault.decode(value["encrypted_value"])) == marker.encode()
    finally:
        vault.wrapping_key.cache_clear()
