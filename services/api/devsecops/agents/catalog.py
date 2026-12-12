"""Workspace model catalog and immutable-revision routing for investigations."""

from datetime import timedelta
from typing import Literal
from uuid import UUID, uuid4

from fastapi import APIRouter
from pydantic import Field, SecretStr
from sqlalchemy import func, select

from ..errors import Problem
from ..pipelines.state import now
from ..repositories.connections import prefix, sealed_item
from ..repositories.internal import call
from ..repositories.project_scope import ScopedProject, require_active
from ..security import DB, Principal
from ..workspaces import MANAGERS, Scope, audit, lock_workspace_role, require_role
from .contracts import LOCAL_PROVIDERS, Agent, Contract, Profile
from .models import Event, ModelProvider, ProjectSharing, Settings
from .providers import ProviderError, endpoint
from .queue import call_gateway, transaction

workspace = APIRouter(prefix=prefix + "/ai", tags=["AI Providers"])
project = APIRouter(prefix=prefix + "/projects/{project_id}/ai", tags=["AI Providers"])
TRANSIENT = {"provider_unavailable", "provider_timeout", "provider_rate_limited"}


class Configuration(Contract):
    label: str = Field(min_length=1, max_length=80)
    revision: int = Field(default=0, ge=0)
    profile: Profile
    api_key: SecretStr | None = Field(default=None, max_length=1024)
    clear_key: bool = False


class AgentModel(Contract):
    provider_id: UUID
    model: str | None = Field(default=None, pattern=r"^[A-Za-z0-9][A-Za-z0-9_.:/@-]{0,119}$")
    temperature: float | None = Field(default=None, ge=0, le=2)
    output_tokens: int | None = Field(default=None, ge=192, le=2048)
    context_chars: int | None = Field(default=None, ge=2000, le=16000)
    timeout_seconds: int | None = Field(default=None, ge=3, le=120)
    retries: int | None = Field(default=None, ge=0, le=2)
    investigation_tokens: int | None = Field(default=None, ge=2048, le=50000)


class Routing(Contract):
    revision: int = Field(ge=0)
    default: UUID | None = None
    fallback: UUID | None = None
    overrides: dict[Agent | Literal["remediation"], AgentModel] = Field(default_factory=dict, max_length=9)


class Sharing(Contract):
    allow_external: bool


def routing_view(routing):
    return {key: routing[key] for key in ("default", "fallback", "overrides", "embedding") if key in routing}


def metadata(row):
    return {"id": row.id, "label": row.label, "revision": row.revision, "profile": row.profile,
            "has_key": bool(row.credential), "health": row.health}


def scoped_provider(db, organization, identity):
    row = db.scalar(select(ModelProvider).where(ModelProvider.organization_id == organization, ModelProvider.id == identity))
    if row is None:
        raise Problem(404, "model_provider_not_found", "AI provider not found.")
    return row


def configured(row):
    return {"subject_id": str(row.id), "envelope": row.credential} if row.credential else None


def save_provider(db, scope, actor, body, row=None):
    require_role(lock_workspace_role(db, scope, actor), MANAGERS)
    if row:
        db.refresh(row)
    if body.revision != (row.revision if row else 0):
        raise Problem(409, "model_provider_changed", "Reload the provider configuration before saving.")
    try:
        endpoint(body.profile)
    except ProviderError as error:
        raise Problem(422, "provider_endpoint_denied", "Use an endpoint approved by the platform operator.") from error
    identity = row.id if row else uuid4()
    value = row.credential if row else None
    profile = body.profile.model_dump()
    if body.clear_key or row and (row.profile["provider"], row.profile["endpoint"]) != (profile["provider"], profile["endpoint"]):
        value = None
    if body.api_key:
        value = call("vault", "/v1/seal", {"items": [{"binding": sealed_item("ai-provider", scope.id, identity),
                     "value": body.api_key.get_secret_value()}]})["items"][0]
    saved = ModelProvider(id=identity, organization_id=scope.id, label=body.label, revision=body.revision + 1,
                          profile=profile, credential=value, health={"status": "untested" if profile["enabled"] else "disabled"})
    db.merge(saved)
    config = db.get(Settings, scope.id)
    if config:
        config.revision += 1
        if config.routing.get("default") == str(identity):
            config.profile, config.credential, config.health = profile, configured(saved), saved.health
            config.automatic_since = (config.automatic_since or now()) if profile["enabled"] and profile["automatic"] else None
    audit(db, scope.id, actor, "ai.provider_saved", str(identity))
    return metadata(saved)


@workspace.get("/providers")
def providers(db: DB, scope: Scope):
    require_role(scope, MANAGERS)
    rows = db.scalars(select(ModelProvider).where(ModelProvider.organization_id == scope.id).order_by(ModelProvider.created_at))
    config = db.get(Settings, scope.id)
    return {"items": [metadata(row) for row in rows], "routing": routing_view(config.routing) if config else {},
            "revision": config.revision if config else 0}


@workspace.post("/providers", status_code=201)
def create(body: Configuration, db: DB, scope: Scope, actor: Principal):
    return save_provider(db, scope, actor, body)


@workspace.put("/providers/{provider_id}")
def update(provider_id: UUID, body: Configuration, db: DB, scope: Scope, actor: Principal):
    require_role(scope, MANAGERS)
    return save_provider(db, scope, actor, body, scoped_provider(db, scope.id, provider_id))


@workspace.delete("/providers/{provider_id}", status_code=204)
def remove(provider_id: UUID, db: DB, scope: Scope, actor: Principal):
    require_role(lock_workspace_role(db, scope, actor), MANAGERS)
    row = scoped_provider(db, scope.id, provider_id)
    cfg = db.get(Settings, scope.id)
    if cfg:
        routing = cfg.routing
        if str(provider_id) in (routing.get("default"), routing.get("fallback")) or any(
            item["provider_id"] == str(provider_id) for item in routing.get("overrides", {}).values()
        ):
            raise Problem(409, "model_provider_in_use", "Remove this provider from agent routing before removing its configuration.")
    db.delete(row)
    audit(db, scope.id, actor, "ai.provider_removed", str(provider_id))


@workspace.post("/providers/{provider_id}/discover")
async def discover_models(provider_id: UUID, db: DB, scope: Scope):
    require_role(scope, MANAGERS)
    row = scoped_provider(db, scope.id, provider_id)
    try:
        return await call_gateway("/v1/discover-models", {"organization_id": str(scope.id), "profile": row.profile,
                                  "credential": configured(row)}, timeout=row.profile["timeout_seconds"] + 6)
    except Problem as error:
        return {"status": "unavailable", "connection_verified": False, "models": [], "reason": error.code}


@workspace.post("/providers/{provider_id}/probe")
async def probe(provider_id: UUID, db: DB, scope: Scope, actor: Principal):
    require_role(scope, MANAGERS)
    row = scoped_provider(db, scope.id, provider_id)
    revision = row.revision
    try:
        health = await call_gateway("/v1/probe-model", {"organization_id": str(scope.id), "profile": row.profile,
                                    "credential": configured(row)}, timeout=row.profile["timeout_seconds"] + 6)
    except Problem as error:
        health = {"status": "unavailable", "reason": error.code, "capabilities": [], "models": []}
    require_role(lock_workspace_role(db, scope, actor), MANAGERS)
    db.refresh(row)
    if row.revision != revision:
        raise Problem(409, "model_provider_changed", "The provider configuration changed during connectivity testing.")
    row.health = {**health, "checked_at": now().isoformat()}
    audit(db, scope.id, actor, "ai.provider_checked", str(row.id))
    return row.health


def capable(row, model=None):
    if not row.profile.get("enabled") or "structured-json" not in row.health.get("capabilities", []):
        return False
    if not model or model == row.profile["model"]:
        return True
    discovered = row.health.get("models") or []
    return model in discovered or f"{model}:latest" in discovered


@workspace.put("/routing")
def set_routing(body: Routing, db: DB, scope: Scope, actor: Principal):
    require_role(lock_workspace_role(db, scope, actor), MANAGERS)
    cfg = db.get(Settings, scope.id)
    if body.revision != (cfg.revision if cfg else 0):
        raise Problem(409, "ai_settings_changed", "Reload AI routing before saving.")
    if body.fallback and (not body.default or body.default == body.fallback):
        raise Problem(422, "invalid_model_fallback", "Select a different default and fallback provider.")
    default = scoped_provider(db, scope.id, body.default) if body.default else None
    for identity, model in [(body.default, None), (body.fallback, None),
                            *((item.provider_id, item.model) for item in body.overrides.values())]:
        if identity and not capable(scoped_provider(db, scope.id, identity), model):
            raise Problem(409, "model_capability_unverified", "Test structured responses for the selected provider and model first.")
    previous = dict(cfg.routing) if cfg else {}
    legacy = previous.pop("legacy", None)
    if default:
        if cfg and not previous.get("default"):
            legacy = {"profile": cfg.profile, "credential": cfg.credential, "health": cfg.health}
        if legacy:
            previous["legacy"] = legacy
        profile, secret, health = default.profile, configured(default), default.health
    elif legacy:
        profile, secret, health = legacy["profile"], legacy["credential"], legacy["health"]
    elif cfg and not previous.get("default"):
        profile, secret, health = cfg.profile, cfg.credential, cfg.health
    else:
        profile, secret, health = Profile().model_dump(), None, {}
    saved = Settings(organization_id=scope.id, actor_id=actor.id, revision=body.revision + 1,
                     profile=profile, credential=secret, health=health,
                     routing={**previous, **body.model_dump(mode="json", exclude={"revision"})},
                     automatic_since=now() if profile["enabled"] and profile["automatic"] else None)
    db.merge(saved)
    audit(db, scope.id, actor, "ai.routing_saved", str(saved.revision))
    return {"revision": saved.revision, "routing": routing_view(saved.routing)}


@project.get("/sharing")
def sharing(db: DB, target: ScopedProject):
    row = db.get(ProjectSharing, target.id)
    return {"allow_external": bool(row and row.allow_external)}


@project.put("/sharing")
def share(body: Sharing, db: DB, target: ScopedProject, scope: Scope, actor: Principal):
    require_role(lock_workspace_role(db, scope, actor), MANAGERS)
    require_active(target)
    db.merge(ProjectSharing(organization_id=scope.id, project_id=target.id, allow_external=body.allow_external))
    audit(db, scope.id, actor, "ai.project_sharing_changed", "enabled" if body.allow_external else "disabled", project_id=target.id)
    return body


def check_sharing(job, cfg, profile):
    if profile.provider in LOCAL_PROVIDERS:
        return
    with transaction() as db:
        row = db.get(ProjectSharing, job.project_id)
        if not row or row.organization_id != job.organization_id or not row.allow_external:
            raise Problem(403, "model_project_sharing_denied", "This project has not authorized hosted inference.")


def resolve(job, cfg, agent, *, fallback=False):
    override = cfg.routing.get("overrides", {}).get(agent) or {}
    selected = cfg.routing.get("fallback") if fallback else override.get("provider_id") or cfg.routing.get("default")
    if not selected:
        return Profile.model_validate(cfg.profile), cfg.credential, None
    with transaction() as db:
        row = scoped_provider(db, job.organization_id, UUID(selected))
        overrides = {} if fallback else {key: value for key, value in override.items() if key != "provider_id" and value is not None}
        if not capable(row, overrides.get("model")):
            raise Problem(409, "model_capability_unverified", "The configured provider needs a current structured response check.")
        profile = Profile.model_validate({**row.profile, **overrides})
        return profile, configured(row), selected


@workspace.get("/usage")
def usage(db: DB, scope: Scope):
    require_role(scope, MANAGERS)
    payload = Event.payload
    rows = db.execute(select(payload["provider"].astext.label("provider"), payload["model"].astext.label("model"),
                Event.agent.label("agent"), payload["outcome"].astext.label("outcome"), func.count().label("requests"),
                func.sum(payload["input_tokens"].as_integer()).label("input_tokens"),
                func.sum(payload["output_tokens"].as_integer()).label("output_tokens"),
                func.avg(payload["duration_ms"].as_integer()).label("average_duration_ms"),
                func.sum(payload["estimated_cost_micros"].as_integer()).label("estimated_cost_micros"))
                .where(Event.organization_id == scope.id, Event.kind == "usage.request",
                       Event.created_at >= func.now() - timedelta(days=30))
                .group_by("provider", "model", "agent", "outcome").order_by(func.count().desc()).limit(200))
    return {"days": 30, "items": [dict(row._mapping) for row in rows]}


class EmbeddingModel(Contract):
    revision: int = Field(ge=0)
    provider_id: UUID | None = None
    model: str = Field(default="", pattern=r"^(?:[A-Za-z0-9][A-Za-z0-9_.:/@-]{0,119})?$")


@workspace.put("/embedding")
async def embedding(body: EmbeddingModel, db: DB, actor: Principal, scope: Scope):
    from .embeddings import space_for

    require_role(scope, MANAGERS)
    result = None
    row = None
    if body.provider_id:
        if not body.model:
            raise Problem(422, "embedding_model_required", "Enter an embedding model identifier.")
        row = scoped_provider(db, scope.id, body.provider_id)
        row_revision = row.revision
        profile = Profile.model_validate({**row.profile, "model": body.model})
        result = await call_gateway("/v1/embed-model", {"organization_id": str(scope.id), "profile": profile.model_dump(),
                                    "credential": configured(row), "texts": ["Embedding connectivity check"]},
                                    timeout=profile.timeout_seconds + 5)
    require_role(lock_workspace_role(db, scope, actor), MANAGERS)
    cfg = db.get(Settings, scope.id, populate_existing=True)
    if body.revision != (cfg.revision if cfg else 0):
        raise Problem(409, "ai_settings_changed", "Reload AI routing before configuring embeddings.")
    selection = None
    if result:
        db.refresh(row)
        if row.revision != row_revision:
            raise Problem(409, "model_provider_changed", "The embedding provider changed during connectivity testing.")
        dimensions = result["dimensions"]
        selection = {"provider_id": str(row.id), "provider_revision": row.revision, "model": body.model,
                     "dimensions": dimensions, "space": space_for(row, body.model, dimensions)}
    if cfg is None:
        cfg = Settings(organization_id=scope.id, actor_id=actor.id, revision=0, profile=Profile().model_dump(),
                       credential=None, health={}, routing={})
        db.add(cfg)
    cfg.revision += 1
    cfg.routing = {**cfg.routing, "embedding": selection}
    audit(db, scope.id, actor, "ai.embedding_configured", str(row.id) if row else "ollama-default")
    return {"revision": cfg.revision, "routing": routing_view(cfg.routing)}
