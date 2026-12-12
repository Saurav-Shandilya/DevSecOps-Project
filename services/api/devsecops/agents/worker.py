"""Private worker process. It polls stored platform events and executes fenced jobs."""

import asyncio
import logging
from uuid import uuid4

from sqlalchemy import and_, delete, exists, or_, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from ..db import context, engine
from ..models import Membership
from ..pipelines.models import Event as ExecutionEvent
from ..pipelines.models import Run
from ..pipelines.state import now
from ..repositories.models import Detection
from ..workspaces import MANAGERS
from .contracts import TERMINAL, Profile
from .embeddings import next_batch, user_selection, vectors
from .memory import save_vectors
from .models import Document, Investigation, Settings, Task
from .orchestrator import LeaseLost, claim, event, finish, investigate
from .queue import transaction

logger = logging.getLogger("devsecops.agents")


def route_event(event):
    data = event.data
    if event.kind == "run.status" and data.get("status") in {"failed", "timed_out"}:
        return "run_failed", "execution"
    if event.kind in {"stage.status", "github.evidence_synchronized"} and data.get("status") in {"failed", "timed_out"}:
        key = data.get("stage", "")
        if key.startswith("build"):
            return "build_failed", "build"
        if key.startswith("test"):
            return "test_failed", "test"
    if event.kind == "stage.scan":
        if data.get("report_status") == "completed":
            return ("critical_finding" if data.get("critical", 0) else "scan_completed"), "security"
    if event.kind == "stage.status" and data.get("stage") == "release" and data.get("status") == "blocked":
        return "gate_blocked", "release"
    return None


def scan_new_events():
    with transaction() as queue:
        configurations = list(queue.scalars(select(Settings).where(Settings.automatic_since.is_not(None))
                                            .order_by(Settings.organization_id).limit(200)))
    for configuration in configurations:
        profile = Profile.model_validate(configuration.profile)
        if not profile.enabled or not profile.automatic:
            continue
        items = []
        with Session(engine()) as db, db.begin():
            org = configuration.organization_id
            context(db, actor=configuration.actor_id, organization=org)
            role = db.scalar(select(Membership.role).where(
                Membership.organization_id == org, Membership.user_id == configuration.actor_id,
            ))
            if role not in MANAGERS:
                continue
            floor = configuration.automatic_since
            event_key = "event:" + ExecutionEvent.run_id.cast(Investigation.request_key.type) + ":" + ExecutionEvent.sequence.cast(
                Investigation.request_key.type
            )
            status = ExecutionEvent.data["status"].astext
            stage = ExecutionEvent.data["stage"].astext
            events = db.execute(select(ExecutionEvent, Run).join(Run, Run.id == ExecutionEvent.run_id).where(
                ExecutionEvent.organization_id == org, ExecutionEvent.created_at >= floor,
                or_(
                    and_(ExecutionEvent.kind == "run.status", status.in_(["failed", "timed_out"])),
                    and_(or_(ExecutionEvent.kind == "github.evidence_synchronized",
                             and_(ExecutionEvent.kind == "stage.status",
                                  Run.source["execution_provider"].astext.is_distinct_from("github-actions"))),
                         status.in_(["failed", "timed_out"]), or_(stage.startswith("build"), stage.startswith("test"))),
                    and_(ExecutionEvent.kind == "stage.status", status == "blocked", stage == "release"),
                    and_(ExecutionEvent.kind == "stage.scan", ExecutionEvent.data["report_status"].astext == "completed"),
                ),
                ~exists(select(Investigation.id).where(Investigation.organization_id == org,
                                                       Investigation.request_key == event_key)),
            ).order_by(ExecutionEvent.created_at, ExecutionEvent.sequence).limit(30)).all()
            for event, run in events:
                routed = route_event(event)
                if routed:
                    trigger, topic = routed
                    items.append((run.project_id, run.id, f"event:{run.id}:{event.sequence}", trigger, topic))
            detection_key = "detection:" + Detection.id.cast(Investigation.request_key.type)
            detections = db.scalars(select(Detection).where(
                Detection.organization_id == org, Detection.created_at >= floor,
                ~exists(select(Investigation.id).where(Investigation.organization_id == org,
                                                       Investigation.request_key == detection_key)),
            ).order_by(Detection.created_at).limit(20))
            items.extend((row.project_id, None, f"detection:{row.id}", "repository", "configuration") for row in detections)
        if not items:
            continue
        with transaction() as queue:
            current = queue.get(Settings, configuration.organization_id, with_for_update=True)
            if current.revision != configuration.revision:
                continue
            for project, run_id, key, trigger, topic in items[:30]:
                queue.execute(insert(Investigation).values(
                    id=uuid4(), organization_id=configuration.organization_id, project_id=project, run_id=run_id,
                    actor_id=configuration.actor_id, request_key=key, trigger=trigger, input={"topic": topic},
                    state="queued", provider_revision=configuration.revision,
                    model={"provider": profile.provider, "model": profile.model},
                ).on_conflict_do_nothing(index_elements=["organization_id", "project_id", "request_key"]))


async def maintenance():
    while True:
        try:
            scan_new_events()
            with transaction() as db:
                for job, task in db.execute(select(Investigation, Task).join(
                    Task, Task.investigation_id == Investigation.id,
                ).where(Investigation.state == "cancelled", Task.state.not_in(TERMINAL)).limit(30)):
                    task.state, task.completed_at = "cancelled", now()
                    event(db, job, "agent.state", task.agent, state="cancelled")
                db.execute(delete(Document).where(Document.expires_at <= now()))
                target, rows = next_batch(db)
            if rows:
                with transaction() as db:
                    data = await vectors(db, target.organization_id, target.project_id, [row.content for row in rows], timeout=25)
                if data:
                    with transaction() as db:
                        selection = user_selection(db, target.organization_id)
                        if data["model"] == (selection["space"] if selection else "all-minilm"):
                            save_vectors(db, rows, data)
        except Exception as exc:
            logger.warning("AI maintenance deferred (%s)", type(exc).__name__)
        await asyncio.sleep(6)


async def consume():
    while True:
        try:
            job = claim()
            if job is not None:
                try:
                    await investigate(job)
                except LeaseLost:
                    pass
                except Exception as exc:
                    logger.warning("Investigation processing failed (%s)", type(exc).__name__)
                    try:
                        finish(job, "failed", error="investigation_error")
                    except LeaseLost:
                        pass
                continue
        except Exception as exc:
            logger.warning("AI queue polling deferred (%s)", type(exc).__name__)
        await asyncio.sleep(1)


async def main():
    logging.basicConfig(level=logging.INFO)
    await asyncio.gather(maintenance(), consume(), consume())


if __name__ == "__main__":
    asyncio.run(main())
