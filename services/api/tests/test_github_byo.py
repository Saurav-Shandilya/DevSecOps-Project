"""Provider contract and PostgreSQL checks for the GitHub and model migration."""

import asyncio
import io
import os
import shutil
import zipfile
from types import SimpleNamespace
from uuid import UUID, uuid4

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


def test_all_eight_phases_and_ten_scanners_render_and_lint():
    if not shutil.which("actionlint"):
        pytest.skip("actionlint is absent from this test runtime")
    deployment = {
        "organization_id": str(uuid4()), "project_id": str(uuid4()), "target_id": str(uuid4()),
        "environment": "staging", "provider": "docker",
        "services": [{"name": "api", "port": 8080, "health_path": "/health", "protocol": "http"}],
        "platform_origin": "https://platform.example.com", "require_approval": True,
    }
    graph = generate(
        {"framework": "FastAPI", "install": "pip install -r requirements.txt", "build": "python -m compileall .",
         "test": "pytest", "output_directory": "dist", "dockerfile": "Dockerfile"},
        {"languages": ["Python", "Go"], "manifests": ["requirements.txt", "go.mod"], "dockerfiles": ["Dockerfile"]},
        deployment=deployment,
    )
    # Attach build/test variable references and verify no plaintext secrets enter YAML
    graph.stages[1].variables = ["PYPI_TOKEN", "APP_ENV"]
    raw, unavailable = render(
        graph, Policy(require_approval=True), "main", Runner(),
        variable_kinds={"PYPI_TOKEN": "secret", "APP_ENV": "variable"},
        environment="staging", dockerfile="Dockerfile", snyk_enabled=True, deployment=deployment,
    )
    parsed = validate_workflow(raw, "github")
    assert "concurrency" in parsed
    expected_jobs = {
        "checkout", "build-1", "test-1", "scan-semgrep", "scan-bandit", "scan-gosec",
        "scan-gitleaks", "scan-trivy", "scan-grype", "scan-hadolint", "scan-trivy-image",
        "scan-grype-image", "scan-zap", "scan-syft", "release", "deploy",
    }
    assert expected_jobs <= set(parsed["jobs"])
    assert not unavailable
    build_env = parsed["jobs"]["build-1"]["steps"][1]["env"]
    assert build_env == {"PYPI_TOKEN": "${{ secrets.PYPI_TOKEN }}", "APP_ENV": "${{ vars.APP_ENV }}"}
    assert parsed["jobs"]["deploy"]["permissions"] == {"id-token": "write", "contents": "read"}
    assert parsed["jobs"]["deploy"]["environment"] == "staging"
    lint(raw)


def test_sarif_snyk_spdx_coverage_and_zip_hardening():
    from devsecops.pipelines.github_reconcile import coverage_summary
    from devsecops.scanning.parsers import parse, parse_spdx

    sarif = {
        "version": "2.1.0",
        "runs": [{
            "tool": {"driver": {"name": "semgrep", "rules": [{"id": "python.lang.security.audit.exec",
                     "properties": {"cwe": ["CWE-78"], "tags": ["security"]}}]}},
            "results": [{"ruleId": "python.lang.security.audit.exec", "level": "error",
                         "locations": [{"physicalLocation": {"artifactLocation": {"uri": "app/main.py"},
                                        "region": {"startLine": 42}}}]}],
        }],
    }
    findings, _, truncated = parse("semgrep", sarif)
    assert not truncated and len(findings) == 1
    assert findings[0]["file"] == "app/main.py" and findings[0]["line"] == 42 and findings[0]["cwe"] == ["CWE-78"]

    snyk = {"vulnerabilities": [{"id": "SNYK-PYTHON-URLLIB3-1", "severity": "high", "packageName": "urllib3",
                                 "version": "1.26.0", "fixedIn": ["1.26.18"],
                                 "identifiers": {"CVE": ["CVE-2023-45803"], "CWE": ["CWE-200"]}}]}
    snyk_findings, _, _ = parse("snyk", snyk)
    assert len(snyk_findings) == 1 and snyk_findings[0]["advisories"] == ["CVE-2023-45803"]

    spdx = {"spdxVersion": "SPDX-2.3", "packages": [{"name": "fastapi", "versionInfo": "0.115.0",
            "primaryPackagePurpose": "LIBRARY",
            "externalRefs": [{"referenceType": "purl", "referenceLocator": "pkg:pypi/fastapi@0.115.0"}]}]}
    comps = parse_spdx(spdx)
    assert comps == [{"name": "fastapi", "version": "0.115.0", "purl": "pkg:pypi/fastapi@0.115.0", "type": "LIBRARY"}]

    cov = coverage_summary(b'<coverage line-rate="0.875" branch-rate="0.5" lines-covered="7" lines-valid="8"/>', "coverage.xml")
    assert cov == {"format": "cobertura", "line_percent": 87.5, "branch_percent": 50.0, "lines_covered": 7, "lines_total": 8}

    # Symlink rejection in ZIP
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        info = zipfile.ZipInfo("report.json")
        info.external_attr = 0o120777 << 16
        zf.writestr(info, "/etc/passwd")
    with pytest.raises(ValueError, match="symlinks"):
        archive_member(buf.getvalue(), "report.json")


def test_github_app_webhooks_auto_enroll_dedup_and_ordering(fixture_source, monkeypatch):  # noqa: F811
    import hashlib
    import hmac
    import json
    from secrets import token_urlsafe

    if not shutil.which("actionlint"):
        pytest.skip("actionlint is absent from this test runtime")
    api = client()
    _, owner = account(api, "Auto enroll owner")
    org = workspace(api, owner)
    auth = headers(owner)
    wh_secret = token_urlsafe(32)
    connection = api.post(org + "/connections", headers=auth, json={
        "provider": "github", "label": "App with webhook", "app_id": "12",
        "installation_id": "34", "private_key": str(uuid4()), "webhook_secret": wh_secret,
    }).json()["id"]
    project, draft = import_project(api, owner, org, connection)
    detected = api.post(project + "/onboarding/detect", headers=auth, json={"revision": draft["revision"]}).json()
    saved = api.put(project + "/onboarding/build", headers=auth,
                    json={"revision": detected["revision"],
                          "configuration": {"project_name": "Auto", "framework": "FastAPI", "root": "api", "test": "pytest"}}).json()
    graph = api.post(project + "/pipeline/preview", headers=auth, json={}).json()["graph"]
    version = api.post(project + "/pipeline/versions", headers=auth,
                       json={"revision": saved["revision"], "graph": graph}).json()["id"]
    pub = api.post(project + "/onboarding/publish", headers=auth,
                   json={"revision": saved["revision"], "environment": "testing",
                         "environment_revision": 0, "skip_variables": True})
    assert pub.status_code == 201

    remote = {"commit": SHA, "blob": "e" * 40}

    def provider(db, scope, repo, op, **kw):
        if op == "inspect":
            return remote
        remote["blob"] = blob_sha(kw["workflow"].encode())
        return {"status": "installed", "commit": SHA}

    monkeypatch.setattr(github_api, "source", provider)
    wf = api.post(project + "/pipeline/github/workflows", headers=auth, json={"pipeline_version_id": version}).json()
    api.post(project + f"/pipeline/github/workflows/{wf['id']}/synchronize", headers=auth,
             json={"digest": wf["digest"], "replace_existing": True})

    def send_app(event_name, body_dict):
        raw = json.dumps(body_dict).encode()
        sig = "sha256=" + hmac.new(wh_secret.encode(), raw, hashlib.sha256).hexdigest()
        return api.post(f"/api/v1/webhooks/github/app/{connection}", content=raw,
                        headers={"X-GitHub-Delivery": str(uuid4()), "X-GitHub-Event": event_name,
                                 "X-Hub-Signature-256": sig})

    inst_resp = send_app("installation_repositories", {
        "action": "added", "installation": {"id": 34, "account": {"login": "octo"}, "repository_selection": "selected"},
        "repositories_added": [{"full_name": "octo/repo"}],
    })
    assert inst_resp.status_code == 202 and inst_resp.json()["status"] == "recorded"

    # Push creates an enrolled run; subsequent workflow_run binds the same run instead of duplicating!
    push_resp = send_app("push", {"repository": {"id": 450}, "ref": "refs/heads/main", "after": SHA})
    assert push_resp.status_code == 202
    assert push_resp.json()["enrollment"]["status"] == "enrolled"
    enrolled_id = push_resp.json()["enrollment"]["run_id"]

    wf_resp = send_app("workflow_run", {
        "repository": {"id": 450},
        "workflow_run": {
            "id": 998877, "path": ".github/workflows/devsecops.yml", "head_branch": "main",
            "head_sha": SHA, "run_attempt": 1, "event": "push", "updated_at": "2026-12-12T18:05:00Z",
        },
    })
    assert wf_resp.status_code == 202
    assert wf_resp.json()["enrollment"] == {"status": "bound", "run_id": enrolled_id}

    # Older/stale event must be rejected by ordering guard
    stale_resp = send_app("workflow_run", {
        "repository": {"id": 450},
        "workflow_run": {
            "id": 998877, "path": ".github/workflows/devsecops.yml", "head_branch": "main",
            "head_sha": SHA, "run_attempt": 1, "event": "push", "updated_at": "2026-12-12T18:01:00Z",
        },
    })
    assert stale_resp.json()["enrollment"]["status"] == "stale"

    runs = api.get(project + "/executions").json()["items"]
    assert len(runs) == 1 and runs[0]["id"] == enrolled_id


def test_github_oidc_deployment_authorization_enforces_binding_and_anti_replay(fixture_source, monkeypatch):  # noqa: F811
    import base64
    import hashlib
    import json
    import time

    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.asymmetric import padding, rsa

    from devsecops.deployments import oidc
    from devsecops.pipelines.models import Artifact, Attempt, Result, Run, StageRun, Worker
    from devsecops.scanning.models import ScanReport

    if not shutil.which("actionlint"):
        pytest.skip("actionlint is absent from this test runtime")
    api = client()
    _, requester = account(api, "Deploy requester")
    org = workspace(api, requester)
    org_id = org.rsplit("/", 1)[1]
    auth_req = headers(requester)
    rev_client = client()
    rev_identity, reviewer = account(rev_client, "Deploy reviewer")
    auth_rev = headers(reviewer)
    invitation = api.post(org + "/invitations", headers=auth_req,
                          json={"email": rev_identity["email"], "role": "administrator"}).json()
    assert rev_client.post("/api/v1/invitations/accept", headers=auth_rev,
                           json={"code": invitation["code"]}).status_code == 201

    connection = api.post(org + "/connections", headers=auth_req, json={
        "provider": "github", "label": "Deploy App", "app_id": "12",
        "installation_id": "34", "private_key": str(uuid4()),
    }).json()["id"]
    project, draft = import_project(api, requester, org, connection)
    proj_id = project.rsplit("/", 1)[1]
    detected = api.post(project + "/onboarding/detect", headers=auth_req, json={"revision": draft["revision"]}).json()
    saved = api.put(project + "/onboarding/build", headers=auth_req,
                    json={"revision": detected["revision"],
                          "configuration": {"project_name": "Deployable", "framework": "FastAPI",
                                            "root": "api", "build": "python -m compileall .", "test": "pytest"}}).json()
    target = api.post(project + "/deployment-targets", headers=auth_req, json={
        "name": "prod-cluster", "provider": "kubernetes", "environment": "production", "require_approval": True,
        "services": [{"name": "api", "port": 8080, "protocol": "http", "health_path": "/health", "variables": []}],
    }).json()
    graph = api.post(project + "/pipeline/preview", headers=auth_req, json={}).json()["graph"]
    version = api.post(project + "/pipeline/versions", headers=auth_req,
                       json={"revision": saved["revision"], "graph": graph}).json()["id"]
    remote = {"commit": SHA, "blob": "e" * 40}

    def provider(db, scope, repo, op, **kw):
        if op == "inspect":
            return remote
        remote["blob"] = blob_sha(kw["workflow"].encode())
        return {"status": "installed", "commit": SHA}

    monkeypatch.setattr(github_api, "source", provider)
    wf = api.post(project + "/pipeline/github/workflows", headers=auth_req, json={
        "pipeline_version_id": version, "environment": "production", "target_id": target["id"],
    }).json()
    api.post(project + f"/pipeline/github/workflows/{wf['id']}/synchronize", headers=auth_req,
             json={"digest": wf["digest"], "replace_existing": True})
    run_resp = api.post(project + "/executions", headers=auth_req, json={
        "pipeline_version_id": version, "github_workflow_id": wf["id"], "request_id": str(uuid4()),
        "revision": saved["revision"], "environment": "production", "environment_revision": 0, "skip_variables": True,
    })
    assert run_resp.status_code == 201, run_resp.text
    run_id = UUID(run_resp.json()["id"])

    # Populate succeeded GitHub execution + release evidence directly in DB via executor role
    executor_url = os.getenv("TEST_EXECUTOR_DATABASE_URL")
    if not executor_url:
        pytest.skip("The Compose PostgreSQL executor role is required.")
    executor = create_engine(executor_url, hide_parameters=True)
    with Session(executor) as db, db.begin():
        run = db.get(Run, run_id)
        run.status = "succeeded"
        run.approved_by = UUID(reviewer["id"])
        worker = db.scalar(select(Worker).limit(1))
        if not worker:
            worker = Worker(identity="GitHub Actions test", profile="github-actions",
                            token_digest=hashlib.sha256(b"test-gh").hexdigest(),
                            expires_at=github_reconcile.now(), last_seen_at=github_reconcile.now())
            db.add(worker)
            db.flush()
        from devsecops.pipelines.github_models import GitHubExecution
        gh = db.get(GitHubExecution, run_id)
        gh.provider_run_id = 554433
        gh.provider_attempt = 1
        stages = {row.key: row for row in db.scalars(select(StageRun).where(StageRun.run_id == run_id))}
        for key, st in stages.items():
            st.status = "succeeded"
            att = Attempt(organization_id=UUID(org_id), project_id=UUID(proj_id), run_id=run_id,
                          stage_id=st.id, number=1, status="succeeded", worker_id=worker.id,
                          lease_digest=worker.token_digest, lease_until=github_reconcile.now(), next_log=1)
            db.add(att)
            db.flush()
            if key.startswith("test"):
                db.add(Result(organization_id=UUID(org_id), project_id=UUID(proj_id), run_id=run_id,
                              stage_id=st.id, attempt_id=att.id, summary={"framework": "JUnit XML", "passed": 4, "failed": 0, "skipped": 0}))
            if key == "release":
                inv = b'{"artifacts":[]}'
                db.add(Artifact(organization_id=UUID(org_id), project_id=UUID(proj_id), run_id=run_id,
                                stage_id=st.id, attempt_id=att.id, kind="execution_summary",
                                filename="inv.json", size=len(inv), sha256=hashlib.sha256(inv).hexdigest(),
                                expires_at=github_reconcile.now() + github_reconcile.timedelta(days=1),
                                storage_key="inv", local_bytes=inv))
            if key.startswith("scan-"):
                scanner = key.removeprefix("scan-")
                subj = "sha256:" + "a" * 64 if scanner in {"trivy-image", "grype-image"} else ""
                db.add(ScanReport(organization_id=UUID(org_id), project_id=UUID(proj_id), run_id=run_id,
                                  stage_id=st.id, attempt_id=att.id, scanner=scanner, status="completed",
                                  version="1.0", ruleset="managed-github-v1", image_digest="sha256:" + "b" * 64,
                                  subject_digest=subj, report_digest=hashlib.sha256(b"{}").hexdigest(),
                                  database_updated_at=github_reconcile.now(), commit_sha=SHA,
                                  counts={}, components=[{"name": "fastapi", "version": "0.115.0"}] if scanner == "syft" else []))
    rel = api.post(project + "/releases", headers=auth_req, json={"run_id": str(run_id), "application_version": "1.0.0"})
    assert rel.status_code == 201, rel.text
    dep = api.post(project + "/deployments", headers=auth_req, json={
        "request_id": str(uuid4()), "target_id": target["id"],
        "release_id": rel.json()["id"], "configuration_id": run_resp.json()["configuration_id"],
    })
    assert dep.status_code == 201, dep.text
    assert dep.json()["state"] == "awaiting_approval"

    # Generate RSA keypair for OIDC test JWT signing
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    pub_nums = key.public_key().public_numbers()

    def b64u(data: bytes) -> str:
        return base64.urlsafe_b64encode(data).rstrip(b"=").decode()

    jwk = {"kty": "RSA", "kid": "test-kid", "n": b64u(pub_nums.n.to_bytes((pub_nums.n.bit_length() + 7) // 8, "big")),
           "e": b64u(pub_nums.e.to_bytes((pub_nums.e.bit_length() + 7) // 8, "big"))}
    monkeypatch.setattr(oidc, "fetch_github_jwks", lambda: [jwk])

    def sign_oidc(overrides=None):
        now_ts = int(time.time())
        claims = {
            "iss": "https://token.actions.githubusercontent.com",
            "aud": oidc.expected_audience(),
            "exp": now_ts + 300,
            "nbf": now_ts - 10,
            "jti": str(uuid4()),
            "sub": "repo:fixture/workspace:environment:production",
            "repository": "fixture/workspace",
            "repository_id": "450",
            "sha": SHA,
            "run_id": "554433",
            "run_attempt": "1",
            "environment": "production",
            "ref": "refs/heads/main",
            "job_workflow_ref": "fixture/workspace/.github/workflows/devsecops.yml@refs/heads/main",
            **(overrides or {}),
        }
        hdr = b64u(json.dumps({"alg": "RS256", "typ": "JWT", "kid": "test-kid"}).encode())
        pld = b64u(json.dumps(claims).encode())
        sig = b64u(key.sign(f"{hdr}.{pld}".encode(), padding.PKCS1v15(), hashes.SHA256()))
        return f"{hdr}.{pld}.{sig}"

    auth_payload = {
        "organization_id": org_id, "project_id": proj_id, "target_id": target["id"],
        "environment": "production", "commit_sha": SHA, "provider_run_id": 554433, "provider_attempt": 1,
    }
    # Before approval, OIDC exchange is denied (403)
    assert api.post("/api/v1/deployments/github/authorize", json=auth_payload,
                    headers={"Authorization": "Bearer " + sign_oidc()}).status_code == 403
    # Self-approval is denied (403)
    assert api.post(project + f"/deployments/{dep.json()['id']}/review", headers=auth_req,
                    json={"decision": "approve", "binding_digest": dep.json()["binding_digest"]}).status_code == 403
    # Independent manager approval succeeds
    assert rev_client.post(project + f"/deployments/{dep.json()['id']}/review", headers=auth_rev,
                           json={"decision": "approve", "binding_digest": dep.json()["binding_digest"]}).status_code == 200
    # Direct manual dispatch / wrong run_id bypass is denied (403)
    assert api.post("/api/v1/deployments/github/authorize", json={**auth_payload, "provider_run_id": 111222},
                    headers={"Authorization": "Bearer " + sign_oidc({"run_id": "111222"})}).status_code == 403
    # Mismatched workflow ref is denied (403)
    assert api.post("/api/v1/deployments/github/authorize", json=auth_payload,
                    headers={"Authorization": "Bearer " + sign_oidc({"job_workflow_ref": "fixture/workspace/.github/workflows/rogue.yml@main"})}).status_code == 403
    # Valid OIDC token succeeds and issues short-lived lease
    replay_jwt = sign_oidc()
    ok = api.post("/api/v1/deployments/github/authorize", json=auth_payload,
                  headers={"Authorization": "Bearer " + replay_jwt})
    assert ok.status_code == 200, ok.text
    lease = ok.json()["lease_token"]
    # Replaying the same OIDC token is blocked (403 because deployment already transitioned from queued, or 409 JTI replay)
    assert api.post("/api/v1/deployments/github/authorize", json=auth_payload,
                    headers={"Authorization": "Bearer " + replay_jwt}).status_code in {403, 409}
    # Health report completes deployment
    rep = api.post("/api/v1/deployments/github/report", json={
        "deployment_id": dep.json()["id"], "target_id": target["id"], "environment": "production",
        "commit_sha": SHA, "outcome": "healthy",
        "checks": [{"service": "api", "outcome": "passed", "response_status": 200}],
    }, headers={"Authorization": "Bearer " + lease})
    assert rep.status_code == 200 and rep.json()["state"] == "healthy"


def test_local_ai_connection_modes_and_agent_model_overrides(monkeypatch):
    monkeypatch.setenv("AI_LOCAL_MODEL_ORIGINS", "http://10.0.1.25:11434,https://tunnel.internal:8443")
    with pytest.raises(ProviderError, match="provider_endpoint_denied"):
        endpoint(Profile(provider="ollama", connection_mode="remote_tunnel", endpoint=""))
    assert endpoint(Profile(provider="ollama", connection_mode="remote_tunnel",
                             endpoint="https://tunnel.internal:8443")) == "https://tunnel.internal:8443"
    assert endpoint(Profile(provider="ollama", connection_mode="private_network",
                             endpoint="http://10.0.1.25:11434")) == "http://10.0.1.25:11434"

    row = SimpleNamespace(
        profile={"enabled": True, "model": "qwen2.5:1.5b"},
        health={"capabilities": ["structured-json"], "models": ["qwen2.5:1.5b", "llama3.2:3b"]},
    )
    assert catalog.capable(row, "llama3.2:3b")
    assert not catalog.capable(row, "unknown-model")


def test_github_remediation_pr_and_ai_source_evidence(fixture_source, monkeypatch):  # noqa: F811
    import hashlib
    import json

    from devsecops.agents import evidence as agent_evidence
    from devsecops.agents.models import Evidence, Investigation
    from devsecops.pipelines.models import Attempt, Log, Run, StageRun, Worker
    from devsecops.remediation import api as rem_api
    from devsecops.remediation import governance, proposals

    if not shutil.which("actionlint"):
        pytest.skip("actionlint is absent from this test runtime")
    api = client()
    _, requester = account(api, "Remediate requester")
    org = workspace(api, requester)
    org_id = org.rsplit("/", 1)[1]
    auth_req = headers(requester)
    rev_client = client()
    rev_identity, reviewer = account(rev_client, "Remediate reviewer")
    auth_rev = headers(reviewer)
    invitation = api.post(org + "/invitations", headers=auth_req,
                          json={"email": rev_identity["email"], "role": "administrator"}).json()
    assert rev_client.post("/api/v1/invitations/accept", headers=auth_rev,
                           json={"code": invitation["code"]}).status_code == 201

    connection = api.post(org + "/connections", headers=auth_req, json={
        "provider": "github", "label": "Remediate App", "app_id": "12",
        "installation_id": "34", "private_key": str(uuid4()),
    }).json()["id"]
    project, draft = import_project(api, requester, org, connection)
    proj_id = project.rsplit("/", 1)[1]
    detected = api.post(project + "/onboarding/detect", headers=auth_req, json={"revision": draft["revision"]}).json()
    saved = api.put(project + "/onboarding/build", headers=auth_req,
                    json={"revision": detected["revision"],
                          "configuration": {"project_name": "Rem", "framework": "FastAPI", "root": "api",
                                            "build": "python -m compileall .", "test": "pytest"}}).json()
    graph = api.post(project + "/pipeline/preview", headers=auth_req, json={}).json()["graph"]
    version = api.post(project + "/pipeline/versions", headers=auth_req,
                       json={"revision": saved["revision"], "graph": graph}).json()["id"]
    remote = {"commit": SHA, "blob": "e" * 40}

    def gh_src(db, scope, repo, op, **kw):
        if op == "inspect":
            return remote
        remote["blob"] = blob_sha(kw["workflow"].encode())
        return {"status": "installed", "commit": SHA}

    monkeypatch.setattr(github_api, "source", gh_src)
    wf = api.post(project + "/pipeline/github/workflows", headers=auth_req, json={"pipeline_version_id": version}).json()
    api.post(project + f"/pipeline/github/workflows/{wf['id']}/synchronize", headers=auth_req,
             json={"digest": wf["digest"], "replace_existing": True})
    run_resp = api.post(project + "/executions", headers=auth_req, json={
        "pipeline_version_id": version, "github_workflow_id": wf["id"], "request_id": str(uuid4()),
        "revision": saved["revision"], "environment": "testing", "environment_revision": 0, "skip_variables": True,
    })
    run_id = UUID(run_resp.json()["id"])

    # Enable local Ollama profile in settings
    api.put(org + "/ai/settings", headers=auth_req, json={
        "revision": 0, "enabled": True, "provider": "ollama", "model": "qwen2.5:1.5b", "manual": True,
    })

    # Seed failed build stage + log + completed investigation + evidence
    executor_url = os.getenv("TEST_EXECUTOR_DATABASE_URL")
    if not executor_url:
        pytest.skip("The Compose PostgreSQL executor role is required.")
    executor = create_engine(executor_url, hide_parameters=True)
    with Session(executor) as db, db.begin():
        run = db.get(Run, run_id)
        run.status = "failed"
        worker = db.scalar(select(Worker).limit(1))
        if not worker:
            worker = Worker(identity="GitHub Actions test", profile="github-actions",
                            token_digest=hashlib.sha256(b"test-rem-gh").hexdigest(),
                            expires_at=github_reconcile.now(), last_seen_at=github_reconcile.now())
            db.add(worker)
            db.flush()
        stages = {row.key: row for row in db.scalars(select(StageRun).where(StageRun.run_id == run_id))}
        build_stage = next(st for st in stages.values() if st.key.startswith("build"))
        build_stage.status = "failed"
        build_stage.failure = "SyntaxError in app.py"
        att = Attempt(organization_id=UUID(org_id), project_id=UUID(proj_id), run_id=run_id,
                      stage_id=build_stage.id, number=1, status="failed", worker_id=worker.id,
                      lease_digest=worker.token_digest, lease_until=github_reconcile.now(), next_log=1)
        db.add(att)
        db.flush()
        db.add(Log(organization_id=UUID(org_id), project_id=UUID(proj_id), run_id=run_id,
                   stage_id=build_stage.id, attempt_id=att.id, sequence=1, level="error",
                   text="SyntaxError: invalid syntax at app.py line 2"))

    inv_id = uuid4()
    ai_url = os.getenv("TEST_AI_QUEUE_DATABASE_URL")
    if not ai_url:
        pytest.skip("The Compose PostgreSQL AI worker role is required.")
    ai_engine = create_engine(ai_url, hide_parameters=True)
    with Session(ai_engine) as db, db.begin():
        db.add(Investigation(
            id=inv_id, organization_id=UUID(org_id), project_id=UUID(proj_id), actor_id=UUID(requester["id"]),
            run_id=run_id, request_key="gh-rem-test", trigger="manual", state="completed",
            input={"topic": "build", "request_digest": "x"},
            result={"status": "analyzed", "sections": [{"agent": "build", "status": "analyzed", "problem": "SyntaxError",
                    "observations": [], "hypotheses": [], "recommendations": [], "missing_information": []}]},
        ))
        db.flush()
        db.add(Evidence(
            organization_id=UUID(org_id), project_id=UUID(proj_id), investigation_id=inv_id,
            tool="pinned_repository_file", source={"kind": "file", "id": "app.py", "run_id": str(run_id)},
            facts={"path": "app.py", "commit": SHA, "lines": 2},
        ))

    def fake_internal_call(service, endpoint_path, payload, **kwargs):
        op = payload.get("operation")
        if op == "source_file":
            return {"path": "app.py", "commit": SHA, "sha": "a" * 40, "content": "def run():\n    return 1 +\n"}
        if op == "remediation_pr":
            return {"branch": "remediation-branch", "commit": "f" * 40,
                    "review": {"number": 42, "url": "https://github.com/octo/repo/pull/42", "state": "open",
                               "head": "f" * 40, "review_states": []}}
        if op == "remediation_pr_status":
            return {"number": 42, "url": "https://github.com/octo/repo/pull/42", "state": "open",
                    "merged": False, "head": "f" * 40, "review_states": ["APPROVED"]}
        raise AssertionError(f"Unexpected internal call: {service} {endpoint_path} {op}")

    monkeypatch.setattr("devsecops.repositories.internal.call", fake_internal_call)
    monkeypatch.setattr(proposals, "call", fake_internal_call)
    monkeypatch.setattr(governance, "call", fake_internal_call)
    monkeypatch.setattr(rem_api, "call", fake_internal_call, raising=False)

    async def fake_gateway(endpoint_path, payload, **kwargs):
        return {"content": json.dumps({"line": 2, "replacement": "    return 1 + 1",
                "hypothesis": "Complete binary expression in app.py",
                "expected": "Build succeeds", "side_effects": "None"}),
                "usage": {"input_tokens": 10, "output_tokens": 10}}

    monkeypatch.setattr(proposals, "call_gateway", fake_gateway)

    # Verify AI evidence tool source_file works on GitHub run
    with Session(engine()) as db, db.begin():
        context(db, actor=UUID(requester["id"]), organization=UUID(org_id))
        run_obj = db.get(Run, run_id)
        from devsecops.models import Project
        proj_obj = db.get(Project, UUID(proj_id))
        sc = agent_evidence.Scope(db=db, project=proj_obj, run=run_obj, finding=None)
        items = list(agent_evidence.source_file(sc, agent_evidence.SourceInput(path="app.py")))
        assert len(items) == 1 and "return 1 +" in items[0].facts["code_excerpt"]

    # Generate patch proposal and complete generation
    prop = api.post(project + "/remediation/proposals", headers=auth_req, json={"investigation_id": str(inv_id)})
    assert prop.status_code == 200, prop.text
    prop_id = prop.json()["id"]
    detail = api.get(project + f"/remediation/proposals/{prop_id}", headers=auth_req).json()
    assert detail["state"] == "pending_review" and detail["patch"]["files"] == ["app.py"]
    approval_id = detail["approval"]["id"]

    # Approve and apply -> creates GitHub PR + GitHub validation run
    assert rev_client.post(project + f"/remediation/approvals/{approval_id}/decisions", headers=auth_rev,
                           json={"action": "approve", "comment": "Looks safe"}).status_code == 200
    applied = rev_client.post(project + f"/remediation/approvals/{approval_id}/apply", headers=auth_rev)
    assert applied.status_code == 200, applied.text
    body = applied.json()
    assert body["state"] == "validating" and body["operation"]["remote_request"]["number"] == 42
    assert body["validation_run_id"] is not None


