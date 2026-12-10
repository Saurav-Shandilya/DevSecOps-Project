from itertools import count
from secrets import token_urlsafe
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

from devsecops.config import settings
from devsecops.db import context, engine
from devsecops.main import SCHEMA_VERSION, app
from devsecops.models import BrowserSession, Project, User
from devsecops.security import SESSION_COOKIE, csrf_token, digest, verify_password

API = "/api/v1"
ORIGIN = settings().public_origin
CLIENTS = count(1)


def client():
    return TestClient(app, base_url=ORIGIN, headers={"Origin": ORIGIN},
                      client=(f"test-network-{next(CLIENTS)}", 1234))


def account(api, name):
    body = {"email": f"{uuid4().hex}@example.com", "name": name, "password": token_urlsafe(24)}
    response = api.post(f"{API}/auth/register", json=body)
    assert response.status_code == 201, response.text
    return body, response.json()


def headers(user):
    return {"X-CSRF-Token": user["csrf_token"]}


def workspace(api, user, name="Platform"):
    response = api.post(f"{API}/organizations", headers=headers(user), json={"name": name})
    assert response.status_code == 201, response.text
    return f"{API}/organizations/{response.json()['id']}"


def test_readiness_and_migrated_runtime_role():
    assert client().get(f"{API}/health/ready").json() == {"status": "available"}
    with engine().connect() as db:
        assert db.scalar(text("SELECT version_num FROM alembic_version")) == SCHEMA_VERSION
        role = db.execute(text(
            "SELECT rolsuper, rolbypassrls FROM pg_roles WHERE rolname = current_user"
        )).one()
        assert tuple(role) == (False, False)
        assert db.scalar(text(
            "SELECT count(*) FROM pg_class WHERE relname IN "
            "('organizations','memberships','projects','audit_logs','invitations','user_preferences') "
            "AND relrowsecurity AND relforcerowsecurity"
        )) == 6


def test_session_is_secure_rotated_and_persisted():
    api = client()
    body, created = account(api, "Session owner")
    assert created["theme"] == "light"
    cookie_value = api.cookies.get(SESSION_COOKIE)
    with Session(engine()) as db:
        row = db.get(BrowserSession, digest(cookie_value))
        assert row is not None
        assert db.get(BrowserSession, cookie_value) is None
        assert db.get(User, UUID(created["id"])).password_hash.startswith("$argon2id$")
    assert api.patch(f"{API}/me/preferences", json={"theme": "dark"}).status_code == 403
    assert api.patch(f"{API}/me/preferences", headers=headers(created), json={"theme": "dark"}).status_code == 200
    assert api.patch(f"{API}/me", headers=headers(created), json={"name": "Updated owner"}).status_code == 200
    login = api.post(f"{API}/auth/login", json={key: body[key] for key in ("email", "password")})
    assert login.status_code == 200, login.text
    assert login.json()["theme"] == "dark"
    assert login.json()["name"] == "Updated owner"
    assert "Secure" in login.headers["set-cookie"]
    assert "HttpOnly" in login.headers["set-cookie"]
    assert "SameSite=lax" in login.headers["set-cookie"]
    assert api.cookies.get(SESSION_COOKIE) != cookie_value
    with Session(engine()) as db:
        assert db.get(BrowserSession, digest(cookie_value)) is None
    assert api.post(f"{API}/auth/logout", headers=headers(login.json())).status_code == 204
    assert api.get(f"{API}/me").status_code == 401


def test_bad_credentials_origin_and_sanitized_validation():
    api = client()
    body, _ = account(api, "Origin test")
    rejected = api.post(f"{API}/auth/login", headers={"Origin": "https://untrusted.example"}, json={
        "email": body["email"], "password": body["password"],
    })
    assert rejected.status_code == 403
    bad = api.post(f"{API}/auth/login", json={"email": body["email"], "password": token_urlsafe()})
    assert bad.json()["code"] == "invalid_credentials"
    invalid = api.post(f"{API}/auth/register", json={**body, "email": "invalid", "password": body["password"]})
    assert invalid.status_code == 422
    assert body["password"] not in invalid.text
    assert invalid.headers["cache-control"] == "no-store"


def test_tenant_authorization_metrics_and_database_policy():
    alice, bob = client(), client()
    _, a = account(alice, "Alice")
    _, b = account(bob, "Bob")
    first, second = workspace(alice, a), workspace(bob, b)
    response = alice.post(first + "/projects", headers=headers(a), json={
        "name": "Isolated API", "description": "Test application",
    })
    assert response.status_code == 201, response.text
    project_id = response.json()["id"]
    assert alice.get(first + "/overview").json()["project_count"] == 1
    assert bob.get(second + "/overview").json()["project_count"] == 0
    assert bob.get(first + "/overview").status_code == 404
    assert bob.get(second + f"/projects/{project_id}").status_code == 404
    assert bob.post(first + "/projects", headers=headers(b), json={"name": "Denied"}).status_code == 404
    assert not bob.get(second + "/search", params={"q": "Isolated"}).json()
    assert alice.get(first + "/search", params={"q": "Isolated"}).json()[0]["id"] == project_id
    first_id, second_id, actor_id = UUID(first.split("/")[-1]), UUID(second.split("/")[-1]), UUID(b["id"])
    with Session(engine()) as db, db.begin():
        context(db, actor=actor_id, organization=first_id)
        assert db.scalars(select(Project)).all() == []
        assert db.scalar(text("SELECT count(*) FROM audit_logs")) == 0
        with pytest.raises(DBAPIError), db.begin_nested():
            db.execute(text(
                "INSERT INTO projects (id, organization_id, slug, name, created_by) "
                "VALUES (:id, :org, 'blocked', 'Blocked', :actor)"
            ), {"id": uuid4(), "org": first_id, "actor": actor_id})
    with Session(engine()) as db, db.begin():
        context(db, actor=UUID(a["id"]), organization=first_id)
        assert db.scalar(select(Project.id)) == UUID(project_id)
    with Session(engine()) as db, db.begin():
        assert db.scalar(text("SELECT app_actor()")) is None
        context(db, actor=actor_id, organization=second_id)
        assert db.scalars(select(Project)).all() == []


def test_invitation_roles_and_revocation():
    owner, teammate = client(), client()
    _, admin = account(owner, "Owner")
    recipient, member = account(teammate, "Teammate")
    org = workspace(owner, admin)
    created = owner.post(org + "/invitations", headers=headers(admin), json={
        "email": recipient["email"], "role": "viewer",
    })
    assert created.status_code == 201, created.text
    code = created.json()["code"]
    assert code not in owner.get(org + "/invitations").text
    assert owner.post(f"{API}/invitations/accept", headers=headers(admin), json={"code": code}).status_code == 404
    joined = teammate.post(f"{API}/invitations/accept", headers=headers(member), json={"code": code})
    assert joined.status_code == 201, joined.text
    assert joined.json()["role"] == "viewer"
    assert teammate.post(f"{API}/invitations/accept", headers=headers(member), json={"code": code}).status_code == 404
    assert teammate.get(org + "/overview").json()["member_count"] == 2
    assert teammate.patch(org, headers=headers(member), json={"name": "Denied"}).status_code == 403
    assert teammate.get(org + "/audit-logs").status_code == 403
    assert teammate.post(org + "/projects", headers=headers(member), json={"name": "Denied"}).status_code == 403
    assert owner.patch(org + f"/memberships/{admin['id']}", headers=headers(admin),
                       json={"role": "viewer"}).status_code == 403
    membership = org + f"/memberships/{member['id']}"
    changed = owner.patch(membership, headers=headers(admin), json={"role": "developer"})
    assert changed.status_code == 204, changed.text
    assert teammate.post(org + "/projects", headers=headers(member), json={"name": "Allowed"}).status_code == 201
    assert owner.delete(membership, headers=headers(admin)).status_code == 204
    assert teammate.get(org + "/overview").status_code == 404
    assert "member.removed" in owner.get(org + "/audit-logs").text


def test_invitation_can_be_revoked_before_acceptance():
    owner, teammate = client(), client()
    _, admin = account(owner, "Owner")
    recipient, member = account(teammate, "Teammate")
    org = workspace(owner, admin)
    response = owner.post(org + "/invitations", headers=headers(admin), json={
        "email": recipient["email"], "role": "reviewer",
    }).json()
    invite = response["invitation"]
    assert owner.delete(org + f"/invitations/{invite['id']}", headers=headers(admin)).status_code == 204
    assert teammate.post(f"{API}/invitations/accept", headers=headers(member),
                         json={"code": response["code"]}).status_code == 404


def test_redis_limits_failed_authentication():
    api = client()
    body = {"email": f"{uuid4().hex}@example.com", "password": token_urlsafe(24)}
    for _ in range(settings().auth_attempts):
        assert api.post(f"{API}/auth/login", json=body).status_code == 401
    assert api.post(f"{API}/auth/login", json=body).status_code == 429


def test_security_primitives_and_slug():
    from devsecops.security import hasher
    from devsecops.workspaces import slug

    value = token_urlsafe(24)
    encoded = hasher.hash(value)
    assert verify_password(value, encoded)
    assert not verify_password(value + "x", encoded)
    assert csrf_token(value) != digest(value)
    assert slug("  A / B & C  ") == "a-b-c"
