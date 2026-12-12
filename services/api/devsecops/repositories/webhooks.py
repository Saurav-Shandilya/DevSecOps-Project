import base64
import hashlib
import json
import os
import re
from datetime import UTC, datetime
from secrets import token_bytes, token_urlsafe
from urllib.parse import urlsplit
from uuid import UUID, uuid4

from fastapi import APIRouter, Request
from sqlalchemy import select, text
from starlette.concurrency import run_in_threadpool

from ..errors import Problem
from ..pipelines.github_workflow import WORKFLOW_PATH
from ..security import DB, Principal
from ..workspaces import MANAGERS, Scope, audit, require_role
from .connections import prefix, seal, sealed_item, source
from .contracts import ProviderName
from .internal import call
from .models import Delivery, Receiver
from .onboarding import required_repository, scoped
from .project_scope import ScopedProject, lock_project, require_active
from .providers import SHA

router = APIRouter(prefix=prefix + "/projects/{project_id}", tags=["Repository webhooks"])
ingress = APIRouter(prefix="/webhooks", tags=["Webhook ingress"])
MAX_BODY = 1_000_000
SAFE_DELIVERY = re.compile(r"[A-Za-z0-9_:-]{8,128}")


def callback_origin() -> str:
    origin = os.environ.get("WEBHOOK_PUBLIC_ORIGIN", "")
    url = urlsplit(origin)
    if (url.scheme != "https" or not url.hostname or "." not in url.hostname
            or url.hostname.endswith(".localhost") or url.hostname == "127.0.0.1"
            or url.username or url.password or url.path or url.query or url.fragment):
        raise Problem(409, "webhook_ingress_required", "Configure a public HTTPS webhook ingress to register a hook.")
    return origin


def _view(row: Receiver) -> dict:
    return {
        "id": row.id, "provider": row.provider, "callback_url": row.callback_url,
        "status": "revoked" if row.revoked_at else "registered" if row.provider_hook_id else "pending_registration",
        "provider_hook_id": row.provider_hook_id,
    }


@router.get("/webhooks")
def receivers(db: DB, project: ScopedProject) -> dict:
    rows = db.scalars(select(Receiver).where(Receiver.project_id == project.id,
                     Receiver.organization_id == project.organization_id).order_by(Receiver.created_at.desc()))
    return {"items": [_view(row) for row in rows], "ingress_configured": bool(os.environ.get("WEBHOOK_PUBLIC_ORIGIN"))}


@router.post("/webhooks", status_code=201)
def prepare_receiver(db: DB, scope: Scope, project: ScopedProject) -> dict:
    require_role(scope, MANAGERS)
    origin = callback_origin()
    lock_project(db, project)
    db.refresh(project, ["archived_at"])
    require_active(project)
    repo = required_repository(db, project)
    if repo.connection_id is None:
        raise Problem(409, "webhook_integration_required", "Connect an authorized provider to register webhooks.")
    found = db.scalar(select(Receiver).where(
        Receiver.repository_id == repo.id, Receiver.connection_id == repo.connection_id, Receiver.revoked_at.is_(None),
    ).limit(1))
    if found:
        return _view(found)
    receiver = uuid4()
    key = "whsec_" + base64.b64encode(token_bytes(32)).decode() if repo.provider == "gitlab" else token_urlsafe(32)
    binding = sealed_item("webhook", project.organization_id, receiver, project_id=project.id)
    secret = seal([{"binding": binding, "value": key}])[0]
    row = Receiver(**scoped(project), id=receiver, repository_id=repo.id, connection_id=repo.connection_id,
                   provider=repo.provider, external_repository_id=repo.external_id, encrypted_secret=secret,
                   callback_url=f"{origin}/api/v1/webhooks/{repo.provider}/{receiver}")
    db.add(row)
    db.flush()
    return _view(row)


def _receiver(db: DB, project: ScopedProject, receiver_id: UUID) -> Receiver:
    row = db.scalar(select(Receiver).where(Receiver.id == receiver_id, Receiver.project_id == project.id,
                    Receiver.organization_id == project.organization_id).with_for_update())
    if row is None:
        raise Problem(404, "receiver_not_found", "Webhook receiver not found.")
    return row


@router.post("/webhooks/{receiver_id}/register")
def register_receiver(receiver_id: UUID, db: DB, actor: Principal, scope: Scope, project: ScopedProject) -> dict:
    require_role(scope, MANAGERS)
    row = _receiver(db, project, receiver_id)
    require_active(project)
    if row.revoked_at or not row.encrypted_secret:
        raise Problem(409, "receiver_revoked", "This receiver has been revoked.")
    repo = required_repository(db, project)
    if repo.id != row.repository_id or repo.connection_id != row.connection_id:
        raise Problem(409, "receiver_scope_changed", "Create a receiver for the current repository connection.")
    if row.provider_hook_id is None or row.provider == "github":
        result = source(db, scope, row.provider, row.connection_id, "hook", path=repo.full_name,
                        callback_url=row.callback_url, hook_secret={
                            "binding": sealed_item("webhook", scope.id, row.id, project_id=project.id),
                            "envelope": row.encrypted_secret,
                        })
        row.provider_hook_id = result["provider_hook_id"]
        audit(db, scope.id, actor, "repository.webhook_registered", repo.full_name, project_id=project.id)
    return _view(row)


@router.delete("/webhooks/{receiver_id}", status_code=204)
def remove_receiver(receiver_id: UUID, db: DB, actor: Principal, scope: Scope, project: ScopedProject) -> None:
    require_role(scope, MANAGERS)
    row = _receiver(db, project, receiver_id)
    if row.revoked_at:
        return
    repo = required_repository(db, project)
    if row.provider_hook_id:
        source(db, scope, row.provider, row.connection_id, "remove_hook",
               path=repo.full_name, hook_id=row.provider_hook_id)
    row.revoked_at = datetime.now(UTC)
    row.encrypted_secret = None
    audit(db, scope.id, actor, "repository.webhook_removed", repo.full_name, project_id=project.id)


@router.get("/webhook-deliveries")
def receipt_history(db: DB, project: ScopedProject) -> dict:
    rows = db.scalars(select(Delivery).where(Delivery.project_id == project.id,
                     Delivery.organization_id == project.organization_id)
                     .order_by(Delivery.created_at.desc(), Delivery.id).limit(40))
    return {"items": [{"event": row.event, "ref": row.ref, "commit_sha": row.commit_sha,
                       "created_at": row.created_at,
                       "trigger_state": "verified" if row.event in {"workflow_run", "workflow_job"} else row.trigger_state}
                      for row in rows]}


def event_fields(provider: str, event: str, data: dict) -> tuple[str, str | None, str | None]:
    if provider == "github":
        if event == "ping":
            return "ping", None, None
        if event in {"installation", "installation_repositories"}:
            return event, None, None
        if event in {"workflow_run", "workflow_job"}:
            item = data.get(event) or {}
            return event, item.get("head_branch"), item.get("head_sha")
        if event == "push" and not data.get("deleted"):
            return "push", data.get("ref"), data.get("after")
        if event == "pull_request":
            pull = data.get("pull_request") or {}
            head = pull.get("head") or {}
            return "pull_request", head.get("ref"), head.get("sha")
    else:
        kind = data.get("object_kind")
        if kind == "push" and event == "Push Hook":
            return "push", data.get("ref"), data.get("checkout_sha")
        if kind == "merge_request" and event == "Merge Request Hook":
            changes = data.get("object_attributes") or {}
            return "merge_request", changes.get("source_branch"), (changes.get("last_commit") or {}).get("id")
    return "ignored", None, None


def _parse_timestamp(value: str | None) -> datetime | None:
    if not isinstance(value, str) or not value:
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None


def _enroll_github_event(db: DB, connection_id: UUID | None, ext_repo_id: str, event_type: str,
                         ref: str | None, sha: str | None, data: dict) -> dict | None:
    if event_type in {"workflow_run", "workflow_job"}:
        run = data.get(event_type) or {}
        if event_type == "workflow_run":
            path = (run.get("path") or "").split("@", 1)[0]
            if path and path != WORKFLOW_PATH:
                return {"status": "unrecognized_workflow"}
            run_id = run.get("id")
            display_title = run.get("display_title")
        else:
            wf_name = run.get("workflow_name")
            if wf_name and wf_name not in {"DevSecOps CI"}:
                return {"status": "unrecognized_workflow"}
            run_id = run.get("run_id")
            display_title = None
        attempt = run.get("run_attempt", 1)
        if not (type(run_id) is int and 0 < run_id <= 2**63 - 1 and type(attempt) is int and 0 < attempt < 2**31):
            return {"status": "ignored"}
        branch = (ref or "").removeprefix("refs/heads/")
        if not branch:
            return {"status": "ignored"}
        event_at = _parse_timestamp(run.get("updated_at") or run.get("completed_at") or run.get("started_at"))
        trig = run.get("event") if event_type == "workflow_run" and run.get("event") in {"push", "pull_request"} else "github"
        return db.scalar(text(
            "SELECT public.github_enroll_remote_run(:conn, :repo, :branch, :sha, :trig, :run_id, :attempt, NULL, :title, :ts)"
        ), {"conn": connection_id, "repo": ext_repo_id, "branch": branch, "sha": sha, "trig": trig,
            "run_id": run_id, "attempt": attempt, "title": display_title, "ts": event_at})
    if event_type == "push" and ref and ref.startswith("refs/heads/"):
        branch = ref.removeprefix("refs/heads/")
        return db.scalar(text(
            "SELECT public.github_enroll_remote_run(:conn, :repo, :branch, :sha, 'push', NULL, NULL, NULL, NULL, now())"
        ), {"conn": connection_id, "repo": ext_repo_id, "branch": branch, "sha": sha})
    if event_type == "pull_request":
        action = data.get("action")
        if action and action not in {"opened", "reopened", "synchronize", "ready_for_review"}:
            return {"status": "ignored"}
        pull = data.get("pull_request") or {}
        base_branch = (pull.get("base") or {}).get("ref") or (ref or "").removeprefix("refs/heads/")
        if not base_branch:
            return {"status": "ignored"}
        return db.scalar(text(
            "SELECT public.github_enroll_remote_run(:conn, :repo, :branch, :sha, 'pull_request', NULL, NULL, NULL, NULL, now())"
        ), {"conn": connection_id, "repo": ext_repo_id, "branch": base_branch, "sha": sha})
    return None


def record_webhook(db: DB, provider: str, receiver_id: UUID, headers, payload: bytes) -> dict:
    receiver = db.scalar(text("SELECT public.app_receiver(:id)"), {"id": receiver_id})
    if not receiver or receiver["provider"] != provider:
        raise Problem(404, "receiver_not_found", "Webhook receiver not found.")
    if provider == "github":
        delivery, signature = headers.get("X-GitHub-Delivery", ""), headers.get("X-Hub-Signature-256", "")
        timestamp, event = "", headers.get("X-GitHub-Event", "")
    else:
        delivery, signature = headers.get("webhook-id", ""), headers.get("webhook-signature", "")
        timestamp, event = headers.get("webhook-timestamp", ""), headers.get("X-Gitlab-Event", "")
    if not SAFE_DELIVERY.fullmatch(delivery) or not signature or len(signature) > 512 or len(timestamp) > 32:
        raise Problem(401, "webhook_signature_invalid", "The webhook signature could not be verified.")
    verification = call("vault", "/v1/verify-webhook", {
        "binding": sealed_item("webhook", receiver["organization_id"], receiver_id, project_id=receiver["project_id"]),
        "envelope": receiver["encrypted_secret"], "provider": provider, "delivery": delivery, "timestamp": timestamp,
        "signature": signature, "body": base64.b64encode(payload).decode(),
    })
    if not verification["valid"]:
        raise Problem(401, "webhook_signature_invalid", "The webhook signature could not be verified.")
    try:
        data = json.loads(payload)
        repository = data.get("repository" if provider == "github" else "project") or {}
        repository_id = repository.get("id")
        event_type, ref, sha = event_fields(provider, event, data)
    except (AttributeError, TypeError, ValueError, RecursionError) as exc:
        raise Problem(422, "invalid_webhook_payload", "The webhook payload does not match the event type.") from exc
    if str(repository_id) != receiver["external_repository_id"]:
        raise Problem(403, "webhook_repository_mismatch", "The event does not match the connected repository.")
    if event_type in {"ignored", "installation", "installation_repositories"}:
        return {"status": "ignored"}
    if event_type != "ping" and (
        not isinstance(sha, str) or not SHA.fullmatch(sha) or not sha.strip("0")
        or not isinstance(ref, str) or not 0 < len(ref) <= 250
        or any(ord(char) < 32 for char in ref)
    ):
        raise Problem(422, "invalid_webhook_revision", "The event is missing a supported branch or commit.")
    inserted = db.scalar(text("SELECT public.app_record_delivery(:receiver, :id, :digest, :event, :ref, :sha)"),
                         {"receiver": receiver_id, "id": delivery,
                          "digest": hashlib.sha256(payload).hexdigest(), "event": event_type, "ref": ref, "sha": sha})
    if inserted and provider == "github" and event_type != "ping":
        if event_type in {"workflow_run", "workflow_job"}:
            run = data[event_type]
            run_id = run.get("id") if event_type == "workflow_run" else run.get("run_id")
            attempt = run.get("run_attempt", 1)
            if type(run_id) is int and 0 < run_id <= 2**63 - 1 and type(attempt) is int and 0 < attempt < 2**31:
                db.execute(text("SELECT public.github_wake_run(:receiver, :run, :attempt)"),
                           {"receiver": receiver_id, "run": run_id, "attempt": attempt})
        _enroll_github_event(db, None, str(repository_id), event_type, ref, sha, data)
    return {"status": "recorded" if inserted else "duplicate"}


def record_app_webhook(db: DB, connection_id: UUID, headers, payload: bytes) -> dict:
    conn = db.scalar(text("SELECT public.app_connection_webhook(:id)"), {"id": connection_id})
    if not conn or conn["provider"] != "github":
        raise Problem(404, "connection_not_found", "GitHub App webhook receiver not found.")
    delivery = headers.get("X-GitHub-Delivery", "")
    signature = headers.get("X-Hub-Signature-256", "")
    event = headers.get("X-GitHub-Event", "")
    if not SAFE_DELIVERY.fullmatch(delivery) or not signature or len(signature) > 512:
        raise Problem(401, "webhook_signature_invalid", "The webhook signature could not be verified.")
    verification = call("vault", "/v1/verify-webhook", {
        "binding": sealed_item("webhook", conn["organization_id"], connection_id),
        "envelope": conn["webhook_secret"], "provider": "github", "delivery": delivery, "timestamp": "",
        "signature": signature, "body": base64.b64encode(payload).decode(),
    })
    if not verification["valid"]:
        raise Problem(401, "webhook_signature_invalid", "The webhook signature could not be verified.")
    try:
        data = json.loads(payload)
        event_type, ref, sha = event_fields("github", event, data)
        repository = data.get("repository") or {}
        ext_repo_id = str(repository["id"]) if repository.get("id") is not None else None
        action = data.get("action") if isinstance(data.get("action"), str) else None
    except (AttributeError, TypeError, ValueError, RecursionError) as exc:
        raise Problem(422, "invalid_webhook_payload", "The webhook payload does not match the event type.") from exc
    if event_type == "ignored":
        return {"status": "ignored"}
    if event_type not in {"ping", "installation", "installation_repositories"} and (
        not ext_repo_id
        or not isinstance(sha, str) or not SHA.fullmatch(sha) or not sha.strip("0")
        or not isinstance(ref, str) or not 0 < len(ref) <= 250
        or any(ord(char) < 32 for char in ref)
    ):
        raise Problem(422, "invalid_webhook_revision", "The event is missing a supported branch or commit.")
    inserted = db.scalar(text(
        "SELECT public.app_record_app_delivery(:conn, :id, :digest, :event, :repo, :ref, :sha, :action)"
    ), {"conn": connection_id, "id": delivery, "digest": hashlib.sha256(payload).hexdigest(),
        "event": event_type, "repo": ext_repo_id, "ref": ref, "sha": sha, "action": action})
    if not inserted:
        return {"status": "duplicate"}
    if event_type in {"installation", "installation_repositories"}:
        inst = data.get("installation") or {}
        meta = {
            "last_event": event_type,
            "action": action,
            "installation_id": str(inst.get("id")) if inst.get("id") is not None else None,
            "account": (inst.get("account") or {}).get("login"),
            "repository_selection": inst.get("repository_selection"),
            "suspended_at": inst.get("suspended_at"),
            "updated_at": datetime.now(UTC).isoformat(),
        }
        if event_type == "installation_repositories":
            meta["repositories_added"] = [r.get("full_name") for r in (data.get("repositories_added") or [])[:50]]
            meta["repositories_removed"] = [r.get("full_name") for r in (data.get("repositories_removed") or [])[:50]]
        db.execute(text("SELECT public.app_update_installation_meta(:conn, :meta)"),
                   {"conn": connection_id, "meta": json.dumps(meta)})
        return {"status": "recorded", "event": event_type}
    enrollment = None
    if event_type != "ping" and ext_repo_id:
        enrollment = _enroll_github_event(db, connection_id, ext_repo_id, event_type, ref, sha, data)
    return {"status": "recorded", "enrollment": enrollment}


@ingress.post("/github/app/{connection_id}", status_code=202)
async def receive_app(connection_id: UUID, request: Request, db: DB) -> dict:
    payload = bytearray()
    async for chunk in request.stream():
        if len(payload) + len(chunk) > MAX_BODY:
            raise Problem(413, "webhook_too_large", "The webhook exceeds its payload limit.")
        payload.extend(chunk)
    return await run_in_threadpool(record_app_webhook, db, connection_id, request.headers, bytes(payload))


@ingress.post("/{provider}/{receiver_id}", status_code=202)
async def receive(provider: ProviderName, receiver_id: UUID, request: Request, db: DB) -> dict:
    payload = bytearray()
    async for chunk in request.stream():
        if len(payload) + len(chunk) > MAX_BODY:
            raise Problem(413, "webhook_too_large", "The webhook exceeds its payload limit.")
        payload.extend(chunk)
    return await run_in_threadpool(record_webhook, db, provider, receiver_id, request.headers, bytes(payload))
