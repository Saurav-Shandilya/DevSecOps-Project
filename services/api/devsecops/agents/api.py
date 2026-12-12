"""Public AI surfaces. Authentication, project visibility and source access apply at every lookup."""

import json
import time
from datetime import timedelta
from typing import Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, Query, Request, Response
from fastapi.encoders import jsonable_encoder
from fastapi.responses import StreamingResponse
from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert

from ..errors import Problem
from ..pipelines.api import next_session
from ..pipelines.state import canonical_digest, now
from ..repositories.connections import prefix, sealed_item
from ..repositories.internal import call
from ..repositories.project_scope import ScopedProject, require_active
from ..security import DB, Principal, principal
from ..workspaces import BUILDERS, MANAGERS, Scope, audit, lock_workspace_role, require_role, workspace_scope
from .contracts import TERMINAL, Contract, Profile, SaveProfile, Start, redact
from .embeddings import vectors
from .evidence import AGENT_TOOLS, SearchInput, execute, source_exists
from .memory import Ingest, store_document
from .models import Conversation, Document, Event, Evidence, Investigation, Settings, Task
from .orchestrator import ROLES
from .providers import ProviderError, endpoint
from .queue import call_gateway, evidence_scope, scope_for

workspace = APIRouter(prefix=prefix + "/ai", tags=["AI"])
project = APIRouter(prefix=prefix + "/projects/{project_id}/ai", tags=["AI"])


def setting_view(row: Settings | None):
    if not row:
        return {"revision": 0, "profile": Profile().model_dump(), "has_key": False, "health": {"status": "unconfigured"}}
    return {"revision": row.revision, "profile": row.profile, "has_key": bool(row.credential), "health": row.health,
            "catalog_default": bool((row.routing or {}).get("default"))}


@workspace.get("/settings")
def settings_view(db: DB, scope: Scope):
    require_role(scope, MANAGERS)
    return setting_view(db.get(Settings, scope.id))


@workspace.put("/settings")
def save_settings(body: SaveProfile, db: DB, actor: Principal, scope: Scope):
    require_role(lock_workspace_role(db, scope, actor), MANAGERS)
    current = db.get(Settings, scope.id)
    revision = current.revision if current else 0
    if current and current.routing.get("default"):
        raise Problem(409, "model_catalog_active", "Manage the selected default through AI Providers.")
    if body.revision != revision:
        raise Problem(409, "ai_settings_changed", "Reload the AI settings before saving.")
    profile = Profile.model_validate(body.model_dump(exclude={"api_key", "revision", "clear_key"}))
    if profile.enabled:
        try:
            endpoint(profile)
        except ProviderError as exc:
            raise Problem(422, "provider_endpoint_denied", "Use a provider endpoint approved by the platform operator.") from exc
    credential = current.credential if current else None
    if body.clear_key or current and (
        profile.provider != current.profile["provider"] or profile.endpoint != current.profile["endpoint"]
    ):
        credential = None
    if body.api_key:
        credential = call("vault", "/v1/seal", {"items": [{
            "binding": sealed_item("ai-provider", scope.id, scope.id),
            "value": body.api_key.get_secret_value(),
        }]})["items"][0]
    automatic_since = (current.automatic_since if current else None) or now()
    saved = Settings(organization_id=scope.id, actor_id=actor.id, revision=revision + 1,
                     profile=profile.model_dump(), credential=credential, routing=current.routing if current else {},
                     automatic_since=automatic_since if profile.enabled and profile.automatic else None,
                     health={"status": "untested" if profile.enabled else "disabled"})
    db.merge(saved)
    audit(db, scope.id, actor, "ai.settings_saved", profile.provider)
    return setting_view(saved)


@workspace.post("/settings/probe")
async def probe_settings(db: DB, actor: Principal, scope: Scope):
    require_role(scope, MANAGERS)
    row = db.get(Settings, scope.id)
    if not row or not row.profile.get("enabled"):
        raise Problem(409, "provider_not_configured", "Enable and save a provider before testing connectivity.")
    revision = row.revision
    try:
        health = await call_gateway("/v1/probe", {"organization_id": str(scope.id), "profile": row.profile,
                                                 "credential": row.credential}, timeout=row.profile["timeout_seconds"] + 5)
    except Problem as error:
        health = {"status": "unavailable", "reason": error.code, "models": []}
    require_role(lock_workspace_role(db, scope, actor), MANAGERS)
    db.refresh(row)
    if row.revision != revision:
        raise Problem(409, "ai_settings_changed", "The provider changed while connectivity was being checked.")
    row.health = {**health, "checked_at": now().isoformat()}
    audit(db, scope.id, actor, "ai.provider_checked", health["status"])
    return row.health


def view(row: Investigation, *, detail=False):
    result = {"id": row.id, "project_id": row.project_id, "run_id": row.run_id, "finding_id": row.finding_id,
              "conversation_id": row.conversation_id, "trigger": row.trigger, "state": row.state,
              "model": row.model, "error": row.error, "usage": row.usage, "started_at": row.started_at,
              "completed_at": row.completed_at, "created_at": row.created_at}
    if detail:
        result.update(result=row.result, question=row.input.get("question", ""))
    return result


def topic_for(question: str, intent: str) -> str:
    if intent == "readiness":
        return "release"
    question = question.lower()
    for topic, words in (
        ("test", ("test", "assertion")), ("security", ("vulnerab", "security", "cve", "dependency")),
        ("deployment", ("deploy", "rollout")), ("release", ("release", "approval", "package")),
        ("history", ("between", "histor", "changed", "compare")), ("configuration", ("variable", "pipeline stages")),
    ):
        if any(word in question for word in words):
            return topic
    return "execution"


@workspace.get("/overview")
def overview(db: DB, scope: Scope):
    query = select(Investigation).where(Investigation.organization_id == scope.id)
    counts = dict(db.execute(select(Investigation.state, func.count()).where(Investigation.organization_id == scope.id)
                             .group_by(Investigation.state)).all())
    task_count = db.scalar(select(func.count()).select_from(Task).where(
        Task.organization_id == scope.id, Task.state.not_in({"queued", "waiting_for_agent", *TERMINAL}),
    ))
    latest = list(db.scalars(query.order_by(Investigation.created_at.desc()).limit(40)))
    completed = [job for job in latest if job.started_at and job.completed_at]
    finish_seconds = [max(0, (job.completed_at - job.started_at).total_seconds()) for job in completed]
    validation = dict(db.execute(select(Event.kind, func.count()).where(
        Event.organization_id == scope.id, Event.kind.in_(["validation.accepted", "validation.rejected"]),
    ).group_by(Event.kind)).all())
    reviewed = set(db.scalars(select(Document.origin).where(
        Document.organization_id == scope.id, Document.collection == "decision_memory", Document.expires_at > now(),
        Document.origin.in_([str(row.id) for row in latest]),
    )))
    return {"counts": counts, "active_agents": task_count,
            "average_recent_seconds": sum(finish_seconds) / len(finish_seconds) if finish_seconds else None,
            "recent_tokens": sum(row.usage.get("input_tokens", 0) + row.usage.get("output_tokens", 0) for row in latest),
            "recent_recommendations": sum(len(section["recommendations"]) for row in latest
                                          if row.result and str(row.id) not in reviewed
                                          for section in row.result["sections"]),
            "enabled": bool((settings := db.get(Settings, scope.id)) and settings.profile.get("enabled")),
            "validation": validation, "items": [view(row) for row in latest if not row.conversation_id],
            "definitions": [{"id": key, "responsibility": value, "tools": AGENT_TOOLS[key]} for key, value in ROLES.items()]}


@project.get("/investigations")
def investigations(db: DB, target: ScopedProject, run_id: UUID | None = None, finding_id: UUID | None = None):
    scope = evidence_scope(db, target, run_id, finding_id)
    rows = scope.query(Investigation).where(Investigation.conversation_id.is_(None))
    if run_id:
        rows = rows.where(Investigation.run_id == run_id)
    if finding_id:
        rows = rows.where(Investigation.finding_id == finding_id)
    return {"items": [view(row) for row in db.scalars(rows.order_by(Investigation.created_at.desc()).limit(30))]}


@project.post("/investigations", status_code=201)
def start(body: Start, db: DB, actor: Principal, scope: Scope, target: ScopedProject):
    require_role(scope, BUILDERS)
    require_active(target)
    if body.deployment_id and (not body.run_id or body.intent != "readiness" or body.finding_id):
        raise Problem(422, "deployment_investigation_scope", "Select a deployment and its pipeline for a readiness investigation.")
    evidence = evidence_scope(db, target, body.run_id, body.finding_id, body.deployment_id)
    config = db.get(Settings, scope.id)
    enabled = bool(config and config.profile.get("enabled"))
    if enabled and not config.profile["manual"]:
        raise Problem(403, "manual_ai_disabled", "Manual investigations are disabled in this workspace.")
    if body.intent == "assistant" and not body.question:
        raise Problem(422, "question_required", "Enter a question for the assistant.")
    question = redact(body.question)
    if question != body.question:
        raise Problem(422, "sensitive_question", "Remove credential material from the question.")
    key = f"manual:{actor.id}:{body.request_id}"
    signature = canonical_digest(body.model_dump(mode="json", exclude={"deployment_id"} if not body.deployment_id else None))
    existing = db.scalar(evidence.query(Investigation).where(Investigation.request_key == key))
    if existing:
        if existing.input["request_digest"] != signature:
            raise Problem(409, "ai_request_conflict", "The request identifier is already in use.")
        return view(existing)
    conversation = body.conversation_id
    if conversation:
        previous = db.scalar(evidence.query(Conversation).where(
            Conversation.id == conversation, Conversation.owner_id == actor.id,
        ))
        if not previous or previous.run_id != body.run_id or body.intent != "assistant":
            raise Problem(404, "conversation_not_found", "Assistant conversation not found in this scope.")
    elif body.intent == "assistant":
        conversation = uuid4()
        db.add(Conversation(id=conversation, **scope_for(target), owner_id=actor.id, run_id=body.run_id))
        db.flush()
    id_value = db.scalar(insert(Investigation).values(
        id=uuid4(), **scope_for(target), actor_id=actor.id, run_id=body.run_id, finding_id=body.finding_id,
        conversation_id=conversation, request_key=key, trigger=body.intent,
        input={"question": question, "topic": topic_for(question, body.intent), "request_digest": signature,
               **({"deployment_id": str(body.deployment_id)} if body.deployment_id else {})},
        state="queued" if enabled else "blocked", error=None if enabled else "provider_not_configured",
        completed_at=None if enabled else now(), provider_revision=config.revision if config else None,
        model={key: config.profile[key] for key in ("provider", "model")} if config and enabled else {},
    ).on_conflict_do_nothing(index_elements=["organization_id", "project_id", "request_key"]).returning(Investigation.id))
    if id_value is None:
        raise Problem(409, "ai_request_conflict", "Retry the request using the same identifier.")
    audit(db, scope.id, actor, "ai.investigation_requested", str(id_value), project_id=target.id)
    return view(db.get(Investigation, id_value))


def get_job(db, target, investigation_id, *, lock=False):
    query = select(Investigation).where(Investigation.organization_id == target.organization_id,
                                        Investigation.project_id == target.id, Investigation.id == investigation_id)
    job = db.scalar(query.with_for_update() if lock else query)
    if job is None:
        raise Problem(404, "investigation_not_found", "Investigation not found.")
    return job


@project.get("/investigations/{investigation_id}")
def inspect(investigation_id: UUID, db: DB, target: ScopedProject):
    job = get_job(db, target, investigation_id)
    rows = db.scalars(select(Task).where(Task.investigation_id == job.id).order_by(Task.agent))
    return {**view(job, detail=True), "tasks": [
        {"agent": row.agent, "state": row.state, "dependencies": row.dependencies, "result": row.result,
         "error": row.error, "usage": row.usage, "started_at": row.started_at, "completed_at": row.completed_at}
        for row in rows
    ]}


class Review(Contract):
    decision: Literal["accepted_for_review", "rejected"]


@project.post("/investigations/{investigation_id}/decision")
def decision(investigation_id: UUID, body: Review, db: DB, actor: Principal, scope: Scope, target: ScopedProject):
    require_role(scope, MANAGERS)
    job = get_job(db, target, investigation_id)
    if job.state != "completed" or not job.result or job.result["status"] != "analyzed":
        raise Problem(409, "ai_decision_unavailable", "Review requires a completed, evidence-backed investigation.")
    store_document(db, scope.id, target.id, "decision_memory", str(job.id), "Human review decision: " + body.decision,
                   {"kind": "investigation", "id": str(job.id)})
    audit(db, scope.id, actor, "ai.recommendation_reviewed", body.decision, project_id=target.id)
    return {"decision": body.decision, "investigation_id": job.id}


@project.post("/investigations/{investigation_id}/cancel")
def cancel(investigation_id: UUID, db: DB, actor: Principal, scope: Scope, target: ScopedProject):
    require_role(scope, BUILDERS)
    job = get_job(db, target, investigation_id, lock=True)
    if job.actor_id != actor.id and scope.role not in MANAGERS:
        raise Problem(403, "investigation_cancel_denied", "Only the requester or a workspace manager can cancel this task.")
    if job.state not in TERMINAL:
        job.state, job.completed_at = "cancelled", now()
        audit(db, scope.id, actor, "ai.investigation_cancelled", str(job.id), project_id=target.id)
    return view(job)


@project.get("/investigations/{investigation_id}/evidence")
def evidence(investigation_id: UUID, db: DB, target: ScopedProject):
    job = get_job(db, target, investigation_id)
    scope = evidence_scope(db, target, job.run_id, job.finding_id)
    entries = []
    for row in db.scalars(scope.query(Evidence).where(Evidence.investigation_id == job.id).limit(150)):
        available = source_exists(scope, row.source)
        entries.append({"id": row.id, "tool": row.tool, "source": row.source if available else None,
                        "facts": row.facts if available else {}, "available": available})
    return {"items": entries}


def event_rows(db, job, after):
    return [{"id": row.id, "kind": row.kind, "agent": row.agent, "payload": row.payload, "created_at": row.created_at}
            for row in db.scalars(select(Event).where(Event.investigation_id == job.id, Event.id > after)
                                  .order_by(Event.id).limit(200))]


@project.get("/investigations/{investigation_id}/events")
def events(investigation_id: UUID, db: DB, target: ScopedProject, after: int = Query(0, ge=0)):
    return {"items": event_rows(db, get_job(db, target, investigation_id), after)}


@project.get("/investigations/{investigation_id}/stream")
def stream(investigation_id: UUID, request: Request, db: DB, target: ScopedProject, after: int = Query(0, ge=0)):
    get_job(db, target, investigation_id)
    cursor = request.headers.get("Last-Event-ID", "")
    start_at = max(after, int(cursor)) if cursor.isdecimal() and len(cursor) < 17 else after
    organization_id = target.organization_id

    def produce():
        last = start_at
        deadline = time.monotonic() + 24
        while time.monotonic() < deadline:
            try:
                with next_session() as session:
                    actor = principal(request, session)
                    workspace_scope(organization_id, actor, session)
                    job = get_job(session, target, investigation_id)
                    rows = event_rows(session, job, last)
                    final = job.state in TERMINAL
            except Problem:
                yield "event: access-revoked\ndata: {}\n\n"
                return
            for item in rows:
                last = item["id"]
                yield f"id: {last}\ndata: {json.dumps(jsonable_encoder(item))}\n\n"
            if final and len(rows) < 200:
                yield 'event: finished\ndata: {}\n\n'
                return
            time.sleep(.65)
        yield ": heartbeat\n\n"

    return StreamingResponse(produce(), media_type="text/event-stream", headers={"X-Accel-Buffering": "no"})


@project.get("/conversations")
def conversations(db: DB, actor: Principal, target: ScopedProject):
    rows = db.scalars(select(Investigation).where(
        Investigation.organization_id == target.organization_id, Investigation.project_id == target.id,
        Investigation.actor_id == actor.id, Investigation.conversation_id.is_not(None),
    ).order_by(Investigation.created_at.desc()).limit(40))
    return {"items": [view(row, detail=True) for row in rows]}


@project.get("/memory")
def read_memory(db: DB, target: ScopedProject):
    rows = db.execute(select(Document.id, Document.collection, Document.origin, Document.content, Document.source,
                             Document.revision, Document.expires_at, Document.embedding_model)
                      .where(Document.organization_id == target.organization_id, Document.project_id == target.id,
                             Document.expires_at > now()).order_by(Document.created_at.desc()).limit(80))
    return {"items": [dict(row._mapping) for row in rows]}


@project.get("/memory/search")
async def search(db: DB, target: ScopedProject, q: str = Query(min_length=1, max_length=120)):
    clean = redact(q)
    if clean != q:
        raise Problem(422, "sensitive_search", "Remove credential material from the search.")
    context = evidence_scope(db, target, None, None)
    try:
        result = await vectors(db, target.organization_id, target.id, [clean], timeout=10)
        if result:
            context.embedding = result["vectors"][0]
            context.embedding_space = result["model"]
    except (Problem, KeyError, IndexError):
        pass
    return {"mode": "hybrid" if context.embedding else "keyword",
            **execute(context, "search_memory", SearchInput(query=clean).model_dump(), ("search_memory",)).model_dump()}


@project.post("/memory", status_code=201)
def ingest(body: Ingest, db: DB, scope: Scope, actor: Principal, target: ScopedProject):
    require_role(scope, MANAGERS)
    require_active(target)
    revision = store_document(db, scope.id, target.id, body.collection, body.title, body.text,
                              {"kind": "approved_document", "title": body.title}, body.retention_days)
    audit(db, scope.id, actor, "ai.memory_ingested", str(revision), project_id=target.id)
    return {"revision": revision}


@project.delete("/memory/{document_id}", status_code=204)
def delete_memory(document_id: UUID, db: DB, scope: Scope, actor: Principal, target: ScopedProject):
    from sqlalchemy import delete

    require_role(scope, MANAGERS)
    condition = (Document.organization_id == scope.id, Document.project_id == target.id, Document.id == document_id)
    identity = db.scalar(select(Document.origin, Document.revision).where(*condition).with_only_columns(Document.id))
    if identity is None:
        raise Problem(404, "memory_not_found", "Memory entry not found.")
    db.execute(delete(Document).where(*condition))
    audit(db, scope.id, actor, "ai.memory_deleted", str(document_id), project_id=target.id)
    return Response(status_code=204)


@project.put("/memory/{document_id}/retention")
def retain_memory(document_id: UUID, db: DB, scope: Scope, actor: Principal, target: ScopedProject,
                  days: int = Query(ge=1, le=90)):
    from sqlalchemy import update

    require_role(scope, MANAGERS)
    row = db.execute(update(Document).where(Document.organization_id == scope.id, Document.project_id == target.id,
                                           Document.id == document_id).values(expires_at=now() + timedelta(days=days)))
    if not row.rowcount:
        raise Problem(404, "memory_not_found", "Memory entry not found.")
    audit(db, scope.id, actor, "ai.memory_retention_changed", str(document_id), project_id=target.id)
    return {"retention_days": days}
