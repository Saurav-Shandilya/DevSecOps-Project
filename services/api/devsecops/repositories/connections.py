import json
from datetime import UTC, datetime
from typing import Annotated
from uuid import UUID, uuid4

from fastapi import APIRouter, Query
from pydantic import BaseModel, ConfigDict, Field, SecretStr
from sqlalchemy import select, update

from ..errors import Problem
from ..security import DB, Principal
from ..workspaces import BUILDERS, MANAGERS, Scope, audit, require_role
from .contracts import Enrollment, ProviderName, Selection
from .internal import call
from .models import Connection, Receiver
from .providers import namespace_path

prefix = "/organizations/{organization_id}"
router = APIRouter(prefix=prefix, tags=["Repository providers"])


def _view(row: Connection) -> dict:
    return {"id": row.id, "provider": row.provider, "label": row.label,
            "status": "revoked" if row.revoked_at else "connected", "verified_at": row.verified_at,
            "revoked_at": row.revoked_at,
            "has_webhook_secret": bool(row.webhook_secret),
            "installation": row.installation_meta or {}}


def sealed_item(purpose: str, organization_id: UUID, subject_id: UUID, **scope) -> dict:
    return {"purpose": purpose, "organization_id": str(organization_id), "subject_id": str(subject_id),
            **{key: str(value) for key, value in scope.items()}}


def seal(items: list[dict]) -> list[dict]:
    return call("vault", "/v1/seal", {"items": items})["items"]


def credential(db: DB, scope: Scope, provider: str, connection_id: UUID | None) -> dict | None:
    if connection_id is None:
        return None
    row = db.scalar(select(Connection).where(Connection.id == connection_id, Connection.organization_id == scope.id))
    if row is None or row.provider != provider:
        raise Problem(404, "integration_not_found", "The provider connection is unavailable.")
    if row.revoked_at or row.credential is None:
        raise Problem(409, "integration_revoked", "Reconnect the provider to access this repository.")
    return {"binding": sealed_item("integration", row.organization_id, row.id), "envelope": row.credential}


def source(db: DB, scope: Scope, provider: ProviderName, connection_id: UUID | None, operation: str, **kwargs) -> dict:
    return call("source", "/v1/repository", {
        "credential": credential(db, scope, provider, connection_id), "provider": provider,
        "operation": operation, **kwargs,
    })


def resolve(db: DB, scope: Scope, selection: Selection) -> tuple[dict, dict]:
    path = namespace_path(selection.full_name)
    if selection.provider == "github" and path.count("/") != 1:
        raise Problem(422, "invalid_repository", "Use owner/repository for GitHub.")
    repo = source(db, scope, selection.provider, selection.connection_id, "repository", path=path)
    branch = source(db, scope, selection.provider, selection.connection_id, "branch",
                    path=repo["full_name"], branch=selection.branch)
    return repo, branch


@router.get("/connections")
def list_connections(db: DB, scope: Scope) -> dict:
    rows = db.scalars(select(Connection).where(Connection.organization_id == scope.id)
                      .order_by(Connection.created_at.desc(), Connection.id).limit(100))
    return {"items": [_view(row) for row in rows]}


@router.post("/connections", status_code=201)
def connect(body: Enrollment, db: DB, actor: Principal, scope: Scope) -> dict:
    require_role(scope, MANAGERS)
    identity = uuid4()
    binding = sealed_item("integration", scope.id, identity)
    values = body.credentials()
    envelope = seal([{"binding": binding, "value": json.dumps(values)}])[0]
    verified = call("source", "/v1/repository", {
        "operation": "probe", "provider": body.provider, "credential": {"binding": binding, "envelope": envelope},
    })
    if body.provider == "github" and not body.installation_id:
        values["installation_id"] = verified["installation_id"]
        values.pop("installation_repository", None)
        envelope = seal([{"binding": binding, "value": json.dumps(values)}])[0]
    webhook_envelope = None
    if body.provider == "github" and body.webhook_secret:
        webhook_binding = sealed_item("webhook", scope.id, identity)
        webhook_envelope = seal([{"binding": webhook_binding, "value": body.webhook_secret.get_secret_value()}])[0]
    connection = Connection(id=identity, organization_id=scope.id, provider=body.provider,
                            label=body.label, credential=envelope, webhook_secret=webhook_envelope,
                            verified_at=datetime.now(UTC))
    db.add(connection)
    audit(db, scope.id, actor, "integration.connected", body.label)
    return _view(connection)


@router.post("/connections/{connection_id}/verify")
def verify_connection(connection_id: UUID, db: DB, actor: Principal, scope: Scope) -> dict:
    require_role(scope, MANAGERS)
    row = db.scalar(select(Connection).where(Connection.id == connection_id,
                    Connection.organization_id == scope.id).with_for_update())
    if row is None:
        raise Problem(404, "integration_not_found", "The provider connection is unavailable.")
    source(db, scope, row.provider, connection_id, "probe")
    row.verified_at = datetime.now(UTC)
    return _view(row)


@router.delete("/connections/{connection_id}", status_code=204)
def disconnect(connection_id: UUID, db: DB, actor: Principal, scope: Scope) -> None:
    require_role(scope, MANAGERS)
    row = db.scalar(select(Connection).where(Connection.id == connection_id,
                    Connection.organization_id == scope.id).with_for_update())
    if row is None:
        raise Problem(404, "integration_not_found", "The provider connection is unavailable.")
    if row.revoked_at is None:
        now = datetime.now(UTC)
        row.revoked_at = now
        row.credential = None
        row.webhook_secret = None
        db.execute(update(Receiver).where(Receiver.organization_id == scope.id,
                   Receiver.connection_id == row.id, Receiver.revoked_at.is_(None))
                   .values(revoked_at=now, encrypted_secret=None))
        audit(db, scope.id, actor, "integration.revoked", row.label)


class WebhookSecretUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    webhook_secret: SecretStr = Field(min_length=12, max_length=256)


@router.put("/connections/{connection_id}/webhook-secret")
def set_webhook_secret(connection_id: UUID, body: WebhookSecretUpdate, db: DB, actor: Principal, scope: Scope) -> dict:
    require_role(scope, MANAGERS)
    row = db.scalar(select(Connection).where(Connection.id == connection_id,
                    Connection.organization_id == scope.id).with_for_update())
    if row is None or row.provider != "github":
        raise Problem(404, "integration_not_found", "The GitHub App connection is unavailable.")
    if row.revoked_at:
        raise Problem(409, "integration_revoked", "Reconnect the GitHub App first.")
    binding = sealed_item("webhook", scope.id, row.id)
    row.webhook_secret = seal([{"binding": binding, "value": body.webhook_secret.get_secret_value()}])[0]
    audit(db, scope.id, actor, "integration.webhook_secret_updated", row.label)
    return _view(row)


@router.get("/repository-search")
def search(db: DB, scope: Scope, provider: ProviderName,
           q: Annotated[str, Query(max_length=100)] = "",
           connection_id: UUID | None = None, page: Annotated[int, Query(ge=1, le=35)] = 1) -> dict:
    require_role(scope, BUILDERS)
    query = q.strip()
    if (connection_id is None and len(query) < 2) or (connection_id is None and ":" in query):
        raise Problem(422, "invalid_repository_search", "Enter a repository name or namespace.")
    if "/" in query and page == 1:
        try:
            item = source(db, scope, provider, connection_id, "repository", path=namespace_path(query))
        except Problem as error:
            if error.status != 404:
                raise
        else:
            return {"items": [item], "next_page": None}
    return source(db, scope, provider, connection_id, "search", query=query, page=page)


@router.get("/repository-branches")
def branches(db: DB, scope: Scope, provider: ProviderName,
             full_name: Annotated[str, Query(min_length=3, max_length=250)],
             connection_id: UUID | None = None, q: Annotated[str, Query(max_length=100)] = "",
             page: Annotated[int, Query(ge=1, le=35)] = 1) -> dict:
    require_role(scope, BUILDERS)
    return source(db, scope, provider, connection_id, "branches", path=namespace_path(full_name), query=q, page=page)


@router.get("/repository-branch")
def exact_branch(db: DB, scope: Scope, provider: ProviderName,
                 full_name: Annotated[str, Query(min_length=3, max_length=250)],
                 branch: Annotated[str, Query(min_length=1, max_length=250)],
                 connection_id: UUID | None = None) -> dict:
    require_role(scope, BUILDERS)
    return source(db, scope, provider, connection_id, "branch", path=namespace_path(full_name), branch=branch)
