"""Attach vectors to a versioned model space inside the existing memory corpus."""

import hashlib
from uuid import UUID

from sqlalchemy import case, func, or_, select

from .catalog import configured, scoped_provider
from .contracts import LOCAL_PROVIDERS, Profile
from .models import Document, ModelProvider, ProjectSharing, Settings
from .providers import EMBEDDING_MODEL
from .queue import call_gateway


def space_for(row, model, dimensions):
    return "byo-" + hashlib.sha256(f"{row.id}:{row.revision}:{model}:{dimensions}".encode()).hexdigest()


def user_selection(db, org):
    cfg = db.get(Settings, org)
    return cfg.routing.get("embedding") if cfg else None


async def vectors(db, org, project, texts, *, timeout=20):
    selection = user_selection(db, org)
    if not selection:
        result = await call_gateway("/v1/embed", {"texts": texts}, timeout=timeout)
        return {**result, "model": EMBEDDING_MODEL}
    row = scoped_provider(db, org, UUID(selection["provider_id"]))
    policy = db.get(ProjectSharing, project)
    if row.revision != selection["provider_revision"] or not row.profile.get("enabled") or (
        row.profile["provider"] not in LOCAL_PROVIDERS and not (policy and policy.organization_id == org and policy.allow_external)
    ):
        return None
    profile = Profile.model_validate({**row.profile, "model": selection["model"]})
    reply = await call_gateway("/v1/embed-model", {"organization_id": str(org), "profile": profile.model_dump(),
                               "credential": configured(row), "texts": texts, "dimensions": selection["dimensions"]},
                               timeout=timeout)
    return {**reply, "model": selection["space"]}


def next_batch(db):
    from ..pipelines.state import now

    profile = Settings.routing["embedding"]
    current = profile["space"].astext
    wanted = case((current.is_(None), EMBEDDING_MODEL), else_=current)
    eligible = (select(Document.organization_id, Document.project_id)
        .outerjoin(Settings, Settings.organization_id == Document.organization_id)
        .outerjoin(ProjectSharing, ProjectSharing.project_id == Document.project_id)
        .outerjoin(ModelProvider, (ModelProvider.organization_id == Document.organization_id) &
                   (ModelProvider.id.cast(Document.origin.type) == profile["provider_id"].astext))
        .where(Document.expires_at > now(), or_(Document.embedding.is_(None), Document.embedding_model != wanted),
               or_(current.is_(None), (ModelProvider.profile["enabled"].as_boolean().is_(True)) &
                   (ModelProvider.revision == profile["provider_revision"].as_integer()) &
                   or_(ModelProvider.profile["provider"].astext.in_(LOCAL_PROVIDERS), ProjectSharing.allow_external.is_(True))))
        .order_by(Document.created_at).limit(1))
    target = db.execute(eligible).first()
    if not target:
        return None, []
    selection = user_selection(db, target.organization_id)
    key = selection["space"] if selection else EMBEDDING_MODEL
    rows = list(db.execute(select(Document.id, Document.content).where(
        Document.organization_id == target.organization_id, Document.project_id == target.project_id,
        Document.expires_at > now(), or_(Document.embedding.is_(None), Document.embedding_model != key),
    ).order_by(Document.created_at, func.length(Document.content)).limit(12)))
    return target, rows
