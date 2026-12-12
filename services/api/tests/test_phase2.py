import base64
import hashlib
import hmac
import io
import json
import tarfile
import time
from datetime import UTC, datetime
from pathlib import Path
from secrets import token_bytes, token_urlsafe
from uuid import UUID, uuid4

import httpx
import pytest
from pydantic import SecretStr
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session
from test_foundation import API, account, client, headers, workspace

from devsecops.db import context, engine
from devsecops.errors import Problem
from devsecops.repositories import connections, webhooks
from devsecops.repositories.detection import analyze
from devsecops.repositories.dotenv import parse_dotenv
from devsecops.repositories.internal import call
from devsecops.repositories.models import Configuration, Connection, VariableVersion
from devsecops.repositories.providers import Provider
from devsecops.repositories.vault import (
    Binding,
    OpenItem,
    SealItem,
    seal,
    unseal,
    webhook_valid,
    wrapping_key,
)

SHA = "c" * 40
FIXTURE = Path(__file__).parent / "fixtures" / "multi"


@pytest.fixture
def archive():
    data = io.BytesIO()
    with tarfile.open(fileobj=data, mode="w:gz") as tar:
        for path in sorted(FIXTURE.rglob("*")):
            tar.add(path, arcname=f"fixture-{SHA[:8]}/{path.relative_to(FIXTURE)}", recursive=False)
        # This synthetic marker is staged in the archive in memory. Detection must never read it.
        marker = b"PRIVATE_ENV_VALUE=fixture-marker-should-not-be-captured"
        private = tarfile.TarInfo(f"fixture-{SHA[:8]}/api/.env")
        private.size = len(marker)
        tar.addfile(private, io.BytesIO(marker))
    return data.getvalue()


def test_multiservice_detection_has_evidence_without_values(archive):
    result = analyze(archive, ".")
    assert result["monorepo"] is True
    assert {"Go", "HTML", "Java", "JavaScript", "Python", "TypeScript"} <= set(result["languages"])
    frameworks = {row["framework"]: row for row in result["services"]}
    assert frameworks["Vite"]["commands"]["build"] == "pnpm run build"
    assert frameworks["Vite"]["runtime"] == ">=22"
    assert frameworks["FastAPI"]["entry_point"] == "main.py"
    assert frameworks["Spring Boot"]["runtime"] == "21"
    assert frameworks["Express"]["entry_point"] == "server.js"
    assert frameworks["Next.js"]["technologies"] == ["Next.js", "React"]
    assert frameworks["Django"]["entry_point"] == "manage.py"
    assert {row["manager"] for row in result["services"] if row["framework"] == "Spring Boot"} == {"Gradle", "Maven"}
    assert frameworks["Go"]["commands"]["start"] == "go run ./cmd/site"
    assert frameworks["Static website"]["entry_point"] == "index.html"
    assert result["dockerfiles"] == ["api/Dockerfile"]
    assert result["compose_files"] == ["compose.yaml"]
    assert result["workflows"] == [".github/workflows/checks.yml"]
    names = {item["name"]: item for item in result["environment_hints"]}
    assert names["DATABASE_URL"]["required"] is None
    assert names["DATABASE_URL"]["evidence"][0]["line"] > 0
    assert {"VITE_API_ORIGIN", "CACHE_URL", "SPRING_PROFILES_ACTIVE", "GO_PORT", "APP_MODE"} <= names.keys()
    assert "PRIVATE_ENV_VALUE" not in names
    assert "fixture-marker" not in json.dumps(result)
    nested = analyze(archive, "api")
    assert nested["languages"] == ["Python"]
    assert len(nested["services"]) == 1
    with pytest.raises(Problem, match="repository-relative"):
        analyze(archive, "../unsafe")


def test_docker_archive_cannot_traverse_paths():
    data = io.BytesIO()
    with tarfile.open(fileobj=data, mode="w:gz") as tar:
        path = tarfile.TarInfo("repo/../package.json")
        tar.addfile(path, io.BytesIO())
    with pytest.raises(Problem, match="repository-relative"):
        analyze(data.getvalue(), ".")


def test_dotenv_parser_preserves_literals_and_rejects_duplicates():
    values = parse_dotenv(b'PORT=5000\nexport KEY="multiline\nvalue"\nPASS=${UNEXPANDED} # literal\nEMPTY=\n')
    assert values == {"PORT": "5000", "KEY": "multiline\nvalue", "PASS": "${UNEXPANDED}", "EMPTY": ""}
    with pytest.raises(Problem) as error:
        parse_dotenv(b"KEY=first\nKEY=second\n")
    assert error.value.code == "dotenv_duplicate"
    assert "second" not in error.value.title
    with pytest.raises(Problem) as invalid:
        parse_dotenv(b'KEY="fixture-do-not-echo')
    assert "fixture-do-not-echo" not in invalid.value.title


def test_envelope_aad_and_integrity(monkeypatch):
    key = token_bytes(32).hex()
    monkeypatch.setenv("VAULT_MASTER_KEY", key)
    wrapping_key.cache_clear()
    try:
        binding = Binding(purpose="variable", organization_id=uuid4(), project_id=uuid4(),
                          environment_id=uuid4(), subject_id=uuid4(), value_id=uuid4())
        value = token_urlsafe()
        body = SealItem(binding=binding, value=SecretStr(value))
        first, second = seal(body), seal(body)
        assert first != second
        assert value not in first.model_dump_json()
        assert unseal(OpenItem(binding=binding, envelope=first)).decode() == value
        wrong = binding.model_copy(update={"environment_id": uuid4()})
        with pytest.raises(Problem, match="authenticated"):
            unseal(OpenItem(binding=wrong, envelope=first))
    finally:
        wrapping_key.cache_clear()


def test_provider_archive_redirect_does_not_forward_token(archive):
    def upstream(request):
        if request.url.host == "api.github.com":
            assert request.headers["Authorization"] == "Bearer test-only-token"
            return httpx.Response(302, headers={"location": f"https://codeload.github.com/fixture/multi/{SHA}"})
        assert request.url.host == "codeload.github.com"
        assert "Authorization" not in request.headers
        return httpx.Response(200, stream=httpx.ByteStream(archive))

    with httpx.Client(transport=httpx.MockTransport(upstream)) as transport:
        provider = Provider("github", transport, None)
        provider.headers["Authorization"] = "Bearer test-only-token"
        result = provider.snapshot("fixture/multi", SHA, ".")
    assert result["monorepo"]


@pytest.fixture
def fixture_source(monkeypatch, archive):
    def upstream(service, endpoint, data):
        if service != "source":
            return call(service, endpoint, data)
        operation = data["operation"]
        provider = data["provider"]
        metadata = {
            "provider": provider, "external_id": "450", "full_name": "fixture/workspace",
            "url": f"https://{provider}.com/fixture/workspace", "visibility": "private" if data["credential"] else "public",
            "language": "Python", "updated_at": "2026-12-10T00:00:00Z", "default_branch": "main",
        }
        if operation == "repository":
            return metadata
        if operation == "search":
            return {"items": [metadata], "next_page": None}
        if operation == "branch":
            return {"name": data["branch"], "sha": SHA, "protected": True}
        if operation == "branches":
            return {"items": [{"name": "main", "sha": SHA, "protected": True}], "next_page": None}
        if operation == "detect":
            assert data["sha"] == SHA
            return analyze(archive, data["root"])
        if operation == "commits":
            return {"items": [{"sha": SHA, "date": "2026-12-10T00:00:00Z", "author": "Fixture"}], "next_page": None}
        if operation == "probe":
            assert data["credential"]["binding"]["purpose"] == "integration"
            return {"access_verified": True}
        if operation == "hook":
            assert data["hook_secret"]["binding"]["purpose"] == "webhook"
            return {"provider_hook_id": "102"}
        if operation == "remove_hook":
            return {"removed": True}
        pytest.fail(f"Unexpected fixture operation {operation}")

    monkeypatch.setattr(connections, "call", upstream)


def import_project(api, user, org, connection_id=None, provider="github"):
    payload = {"provider": provider, "connection_id": connection_id, "full_name": "fixture/workspace",
               "branch": "main", "root": ".", "project_name": "Multi-service fixture"}
    response = api.post(org + "/onboarding-drafts", headers=headers(user), json=payload)
    assert response.status_code == 201, response.text
    draft = response.json()
    project = org + "/projects/" + draft["project_id"]
    return project, draft


def test_draft_build_and_secret_lifecycle(fixture_source):
    api = client()
    _, user = account(api, "Phase 2 owner")
    org = workspace(api, user)
    assert api.get(org + "/repository-branches", params={
        "provider": "github", "full_name": "fixture/workspace",
    }).json()["items"][0]["name"] == "main"
    project, draft = import_project(api, user, org)
    assert draft["repository"]["commit_sha"] == SHA
    assert api.get(project + "/onboarding").json() == draft
    assert api.get(project + "/repository/commits").json()["items"][0]["sha"] == SHA
    result = api.post(project + "/onboarding/detect", headers=headers(user), json={"revision": draft["revision"]})
    assert result.status_code == 200, result.text
    detected = result.json()
    assert detected["detection"]["monorepo"]
    build = {"project_name": "Fixture API", "root": "api", "framework": "FastAPI",
             "install": "python -m pip install .", "test": "python -m pytest", "port": 8000, "timeout_seconds": 480}
    body = {"revision": detected["revision"], "configuration": build}
    saved = api.put(project + "/onboarding/build", headers=headers(user), json=body)
    assert saved.status_code == 200, saved.text
    configured = saved.json()
    assert api.get(project + "/onboarding").json()["build"]["timeout_seconds"] == 480
    assert api.put(project + "/onboarding/build", headers=headers(user), json=body).status_code == 409
    assert {row["name"] for row in api.get(project + "/environments").json()["items"]} == {
        "development", "preview", "testing", "staging", "production",
    }

    env = project + "/environments/testing"
    variable = {"name": "DATABASE_URL", "sensitive": True, "required": True, "availability": "runtime"}
    missing = api.put(env + "/variables/DATABASE_URL", headers=headers(user), json={**variable, "revision": 0})
    assert missing.status_code == 200, missing.text
    state = missing.json()
    assert state["missing_required"] == ["DATABASE_URL"]
    publish = {"revision": configured["revision"], "environment": "testing", "environment_revision": state["revision"]}
    assert api.post(project + "/onboarding/publish", headers=headers(user), json=publish).status_code == 422

    secret = token_urlsafe(32)
    written = api.put(env + "/variables/DATABASE_URL", headers=headers(user),
                      json={**variable, "revision": state["revision"], "value": secret})
    assert written.status_code == 200, written.text
    state = written.json()
    assert state["items"][0]["configured"] and state["items"][0]["version"] == 2
    version_id = state["items"][0]["version_id"]
    for path in [env + "/variables", env + "/variables/DATABASE_URL/versions", org + "/audit-logs",
                 env + "/secret-audit-log", project + "/onboarding"]:
        message = api.get(path)
        assert message.status_code == 200
        assert secret not in message.text
        assert "encrypted_value" not in message.text
    with Session(engine()) as db, db.begin():
        context(db, actor=UUID(user["id"]), organization=UUID(org.rsplit("/", 1)[1]))
        row = db.get(VariableVersion, UUID(version_id))
        assert row.encrypted_value["key_id"] == "development-v1"
        assert secret not in json.dumps(row.encrypted_value)
        assert db.scalar(text("SELECT has_column_privilege(current_user, 'environment_variable_versions', "
                              "'encrypted_value', 'UPDATE')")) is False

    payload = b'PORT=8080\nVITE_ORIGIN=https://example.com\n'
    preview = api.post(env + "/variable-import/validate", headers=headers(user),
                       files={"file": (".env", payload, "text/plain")})
    assert preview.status_code == 200, preview.text
    assert "https://" not in preview.text
    denied = api.post(env + "/variable-import/apply", headers=headers(user),
                      data={"revision": state["revision"], "content": payload.decode()})
    assert denied.status_code == 422
    assert denied.json()["code"] == "public_variable_ack_required"
    imported = api.post(env + "/variable-import/apply", headers=headers(user),
                        files={"file": (".env", payload, "text/plain")},
                        data={"revision": state["revision"], "public_ack": "true"})
    assert imported.status_code == 200, imported.text
    state = imported.json()
    assert len(state["items"]) == 3
    assert api.get(project + "/environments/development/variables").json()["items"] == []
    result = api.post(project + "/onboarding/publish", headers=headers(user),
                      json={**publish, "environment_revision": state["revision"]})
    assert result.status_code == 201, result.text
    immutable = result.json()
    assert immutable["snapshot"]["commit_sha"] == SHA and secret not in json.dumps(immutable)
    assert api.get(project + "/configuration-versions").json()["items"] == [immutable]
    revoked = api.post(env + f"/variables/DATABASE_URL/versions/{version_id}/revoke", headers=headers(user),
                       json={"revision": state["revision"]})
    assert revoked.status_code == 200, revoked.text
    assert revoked.json()["missing_required"] == ["DATABASE_URL"]
    removed = api.post(env + "/variables/DATABASE_URL/delete", headers=headers(user),
                       json={"revision": revoked.json()["revision"]})
    assert removed.status_code == 200, removed.text
    assert {item["name"] for item in removed.json()["items"]} == {"PORT", "VITE_ORIGIN"}
    assert api.get(project + "/configuration-versions").json()["items"] == [immutable]
    latest = api.get(project + "/onboarding").json()
    skipped = api.post(project + "/onboarding/publish", headers=headers(user), json={
        "revision": latest["revision"], "environment": "preview", "environment_revision": 0,
        "skip_variables": True,
    })
    assert skipped.status_code == 201, skipped.text
    assert skipped.json()["snapshot"]["variables_skipped"] is True

    other = client()
    _, stranger = account(other, "Other tenant")
    other_org = workspace(other, stranger)
    assert other.get(project + "/onboarding").status_code == 404
    assert other.get(env + "/variables/DATABASE_URL/versions").status_code == 404
    assert other.get(other_org + "/projects/" + draft["project_id"] + "/configuration-versions").status_code == 404
    with Session(engine()) as db, db.begin():
        context(db, actor=UUID(stranger["id"]), organization=UUID(org.rsplit("/", 1)[1]))
        assert db.scalar(select(func.count()).select_from(Configuration)) == 0


def test_project_permissions_filter_listing_search_and_audit(fixture_source):
    owner, guest = client(), client()
    _, admin = account(owner, "Project owner")
    recipient, viewer = account(guest, "Workspace viewer")
    org = workspace(owner, admin)
    project, draft = import_project(owner, admin, org)
    invitation = owner.post(org + "/invitations", headers=headers(admin),
                            json={"email": recipient["email"], "role": "viewer"}).json()
    assert guest.post(API + "/invitations/accept", headers=headers(viewer),
                      json={"code": invitation["code"]}).status_code == 201
    assert guest.get(project + "/onboarding").status_code == 200
    denied = guest.put(project + "/onboarding/build", headers=headers(viewer),
                       json={"revision": draft["revision"], "configuration": {"project_name": "Denied"}})
    assert denied.status_code == 403
    assert owner.put(project + "/access", headers=headers(admin),
                     json={"restricted": True, "user_ids": []}).status_code == 200
    assert guest.get(project + "/onboarding").status_code == 404
    assert guest.get(org + "/repositories").json()["items"] == []
    assert guest.get(org + "/overview").json()["project_count"] == 0
    assert guest.get(org + "/search", params={"q": "fixture"}).json() == []
    assert not any("fixture" in item["subject"] for item in guest.get(org + "/overview").json()["recent_activity"])
    assert owner.put(project + "/access", headers=headers(admin),
                     json={"restricted": True, "user_ids": [viewer["id"]]}).status_code == 200
    assert guest.get(project + "/onboarding").status_code == 200
    variable = {"name": "PORT", "value": "80", "revision": 0, "sensitive": False}
    assert guest.put(project + "/environments/testing/variables/PORT", headers=headers(viewer),
                     json=variable).status_code == 403
    assert owner.patch(org + f"/memberships/{viewer['id']}", headers=headers(admin),
                       json={"role": "developer"}).status_code == 204
    assert guest.put(project + "/environments/testing/variables/PORT", headers=headers(viewer),
                     json=variable).status_code == 200
    assert guest.put(project + "/environments/production/variables/PORT", headers=headers(viewer),
                     json=variable).status_code == 403


@pytest.mark.parametrize("provider", ["github", "gitlab"])
def test_signed_webhook_receipt_replay_and_revoked_connection(fixture_source, monkeypatch, provider):
    api = client()
    _, owner = account(api, "Webhook test owner")
    org = workspace(api, owner)
    monkeypatch.setenv("WEBHOOK_PUBLIC_ORIGIN", "https://hooks.example.com")
    secret = token_bytes(32) if provider == "gitlab" else token_urlsafe(32).encode()
    if provider == "github":
        monkeypatch.setattr(webhooks, "token_urlsafe", lambda size: secret.decode())
        body = {"provider": provider, "label": "Test App", "app_id": "12", "installation_id": "55",
                "private_key": "synthetic-provider-transport-fixture"}
    else:
        monkeypatch.setattr(webhooks, "token_bytes", lambda size: secret)
        body = {"provider": provider, "label": "Test token", "token": token_urlsafe()}
    response = api.post(org + "/connections", headers=headers(owner), json=body)
    assert response.status_code == 201, response.text
    installation = response.json()
    assert "credential" not in installation
    project, _ = import_project(api, owner, org, installation["id"], provider)
    hook = api.post(project + "/webhooks", headers=headers(owner))
    assert hook.status_code == 201, hook.text
    receiver = hook.json()["id"]
    result = api.post(project + f"/webhooks/{receiver}/register", headers=headers(owner))
    assert result.status_code == 200 and result.json()["status"] == "registered", result.text
    payload = json.dumps({"repository": {"id": 450}, "project": {"id": 450}, "object_kind": "push",
                          "ref": "refs/heads/main", "after": SHA, "checkout_sha": SHA}).encode()
    target = API + f"/webhooks/{provider}/{receiver}"
    message_id = str(uuid4())
    if provider == "github":
        event_headers = {"X-GitHub-Delivery": message_id, "X-GitHub-Event": "push",
                         "X-Hub-Signature-256": "sha256=" + hmac.new(secret, payload, hashlib.sha256).hexdigest()}
    else:
        timestamp = str(int(time.time()))
        signed = f"{message_id}.{timestamp}.".encode() + payload
        event_headers = {"webhook-id": message_id, "webhook-timestamp": timestamp, "X-Gitlab-Event": "Push Hook",
                         "webhook-signature": "v1," + base64.b64encode(hmac.new(secret, signed, hashlib.sha256).digest()).decode()}
    assert api.post(target, content=b"tampered", headers=event_headers).status_code == 401
    first = api.post(target, content=payload, headers=event_headers)
    assert first.status_code == 202, first.text
    assert first.json() == {"status": "recorded"}
    assert api.post(target, content=payload, headers=event_headers).json() == {"status": "duplicate"}
    recorded = api.get(project + "/webhook-deliveries").json()["items"]
    assert [item["trigger_state"] for item in recorded] == ["pending_phase_3"]
    pull = json.dumps({"repository": {"id": 450}, "project": {"id": 450}, "object_kind": "merge_request",
                       "pull_request": {"head": {"ref": "fix/config", "sha": SHA}},
                       "object_attributes": {"source_branch": "fix/config", "last_commit": {"id": SHA}}}).encode()
    if provider == "github":
        event_headers["X-GitHub-Delivery"] = str(uuid4())
        event_headers["X-GitHub-Event"] = "pull_request"
        event_headers["X-Hub-Signature-256"] = "sha256=" + hmac.new(secret, pull, hashlib.sha256).hexdigest()
    else:
        event_headers["webhook-id"] = str(uuid4())
        event_headers["X-Gitlab-Event"] = "Merge Request Hook"
        signed = f"{event_headers['webhook-id']}.{timestamp}.".encode() + pull
        event_headers["webhook-signature"] = "v1," + base64.b64encode(hmac.new(secret, signed, hashlib.sha256).digest()).decode()
    assert api.post(target, content=pull, headers=event_headers).json() == {"status": "recorded"}
    assert {item["event"] for item in api.get(project + "/webhook-deliveries").json()["items"]} == {
        "push", "pull_request" if provider == "github" else "merge_request",
    }
    assert api.delete(org + "/connections/" + installation["id"], headers=headers(owner)).status_code == 204
    assert api.post(target, content=payload, headers=event_headers).status_code == 404
    with Session(engine()) as db, db.begin():
        context(db, actor=UUID(owner["id"]), organization=UUID(org.rsplit("/", 1)[1]))
        row = db.get(Connection, UUID(installation["id"]))
        assert row.revoked_at < datetime.now(UTC)
        assert row.credential is None


def test_old_gitlab_signatures_are_rejected():
    body, key, delivery = b'{"event":"fixture"}', token_bytes(32), str(uuid4())
    timestamp = str(int(time.time()) - 600)
    decoded = f"{delivery}.{timestamp}.".encode() + body
    signature = "v1," + base64.b64encode(hmac.new(key, decoded, hashlib.sha256).digest()).decode()
    assert not webhook_valid("gitlab", key, body, delivery, timestamp, signature)


def test_archival_preserves_reads_and_blocks_configuration_writes(fixture_source):
    api = client()
    _, owner = account(api, "Lifecycle owner")
    org = workspace(api, owner)
    project, draft = import_project(api, owner, org)
    archived = api.put(project + "/lifecycle", headers=headers(owner), json={"archived": True})
    assert archived.status_code == 200 and archived.json()["archived_at"] is not None
    assert api.get(org + "/overview").json()["project_count"] == 0
    assert api.get(project + "/onboarding").json()["repository"]["commit_sha"] == SHA
    denied = api.post(project + "/onboarding/detect", headers=headers(owner), json={"revision": draft["revision"]})
    assert denied.status_code == 409 and denied.json()["code"] == "project_archived"
    assert api.put(project + "/lifecycle", headers=headers(owner), json={"archived": False}).status_code == 200
    assert api.get(org + "/overview").json()["project_count"] == 1
    assert api.post(project + "/onboarding/detect", headers=headers(owner), json={"revision": draft["revision"]}).status_code == 200


def test_github_app_mints_and_revokes_installation_token():
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import padding, rsa

    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    pem = key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                            serialization.NoEncryption()).decode()
    issued = token_urlsafe(32)
    requests = []

    def upstream(request):
        requests.append((request.method, request.url.path))
        auth = request.headers["Authorization"]
        if request.method == "POST":
            token = auth.removeprefix("Bearer ")
            signable, signature = token.rsplit(".", 1)
            key.public_key().verify(base64.urlsafe_b64decode(signature + "=="), signable.encode(),
                                    padding.PKCS1v15(), hashes.SHA256())
            return httpx.Response(201, json={"token": issued})
        assert auth == f"Bearer {issued}"
        return httpx.Response(204) if request.method == "DELETE" else httpx.Response(200, json={"total_count": 2})

    with httpx.Client(transport=httpx.MockTransport(upstream)) as transport:
        provider = Provider("github", transport, {"app_id": "101", "installation_id": "202", "private_key": pem})
        provider.authenticate()
        assert provider.probe() == {"access_verified": True, "repository_count": 2}
        provider.close()
    assert requests == [
        ("POST", "/app/installations/202/access_tokens"),
        ("GET", "/installation/repositories"),
        ("DELETE", "/installation/token"),
    ]


@pytest.mark.parametrize("provider", ["github", "gitlab"])
def test_provider_webhook_registration_contract(provider):
    credential = token_urlsafe(32)
    webhook_secret = token_urlsafe(32)
    url = "https://hooks.example.com/api/v1/webhooks/fixture"

    def upstream(request):
        assert request.url.path.endswith("/hooks")
        if request.method == "GET":
            return httpx.Response(200, json=[])
        body = json.loads(request.content)
        if provider == "github":
            assert body["events"] == ["push", "pull_request", "workflow_run", "workflow_job"]
            assert body["config"] == {"url": url, "content_type": "json", "secret": webhook_secret,
                                      "insecure_ssl": "0"}
        else:
            assert request.headers["PRIVATE-TOKEN"] == credential
            assert body["signing_token"] == webhook_secret and body["enable_ssl_verification"]
            assert body["push_events"] and body["merge_requests_events"]
        return httpx.Response(201, json={"id": 42})

    with httpx.Client(transport=httpx.MockTransport(upstream)) as transport:
        connector = Provider(provider, transport, {"token": credential})
        if provider == "gitlab":
            connector.authenticate()
        assert connector.register_webhook("fixture/workspace", url, webhook_secret) == {"provider_hook_id": "42"}
