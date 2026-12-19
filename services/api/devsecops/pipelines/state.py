"""Durable state transitions shared by the control plane and worker broker."""

import hashlib
import json
from datetime import UTC, datetime
from uuid import UUID

from redis.exceptions import RedisError
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..security import cache
from .graph import Graph, Policy, scanner_required, topological
from .models import Event, Run, StageRun, Version

TERMINAL = {"succeeded", "failed", "blocked", "canceled", "skipped", "timed_out"}
FAILED = {"failed", "blocked", "timed_out"}
ACTIVE = {"queued", "preparing", "running", "waiting_for_approval"}
WAKE_CHANNEL = "devsecops:execution:ready"


def now() -> datetime:
    return datetime.now(UTC)


def canonical_digest(value) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def wake() -> None:
    try:
        with cache().pipeline() as connection:
            connection.lpush(WAKE_CHANNEL, "ready")
            connection.ltrim(WAKE_CHANNEL, 0, 99)
            connection.execute()
    except RedisError:
        # PostgreSQL remains the durable queue. Broker polls it when Redis is unavailable.
        pass


def scope_for(run: Run) -> dict:
    return {"organization_id": run.organization_id, "project_id": run.project_id, "run_id": run.id}


def emit(db: Session, run: Run, kind: str, **data) -> int:
    run.next_sequence += 1
    db.add(Event(**scope_for(run), sequence=run.next_sequence, kind=kind, data=data))
    return run.next_sequence


def set_run(db: Session, run: Run, status: str, reason: str | None = None) -> None:
    if status == run.status and reason == run.failure:
        return
    run.status, run.failure = status, reason
    run.completed_at = now() if status in TERMINAL else None
    if status in {"preparing", "running"} and not run.started_at:
        run.started_at = now()
    emit(db, run, "run.status", status=status, reason=reason)


def set_stage(db: Session, run: Run, stage: StageRun, status: str, reason: str | None = None) -> None:
    if status == stage.status and reason == stage.failure:
        return
    stage.status, stage.failure = status, reason
    stage.completed_at = now() if status in TERMINAL else None
    emit(db, run, "stage.status", stage=stage.key, status=status, reason=reason, attempt=stage.attempt_count)


def locked_run(db: Session, run_id: UUID) -> Run | None:
    return db.scalar(select(Run).where(Run.id == run_id).with_for_update())


def stages_for(db: Session, run: Run) -> dict[str, StageRun]:
    return {row.key: row for row in db.scalars(select(StageRun).where(
        StageRun.organization_id == run.organization_id, StageRun.project_id == run.project_id,
        StageRun.run_id == run.id,
    ).order_by(StageRun.created_at, StageRun.key))}


def advance(db: Session, run: Run, *, stage_rows: dict[str, StageRun] | None = None) -> None:
    if run.status in TERMINAL:
        return
    rows = stages_for(db, run) if stage_rows is None else stage_rows
    graph = Graph.model_validate(db.get(Version, run.pipeline_version_id).graph)
    policy = Policy.model_validate(run.policy)
    if policy.require_approval and not run.approved_by:
        set_run(db, run, "waiting_for_approval", "An administrator must approve this run.")
        return
    specs = {item.id: item for item in graph.stages}
    for key in topological(graph):
        spec = specs[key]
        row = rows[key]
        if row.status not in {"pending", "waiting_for_approval"}:
            continue
        if spec.adapter == "unavailable":
            set_stage(db, run, row, "skipped", spec.reason)
            continue
        if spec.approval and not run.approved_by:
            set_stage(db, run, row, "waiting_for_approval", "An administrator must approve this stage.")
            continue
        if policy.stop_on_failure and any(item.status in FAILED for item in rows.values()) and spec.condition != "always":
            set_stage(db, run, row, "blocked", "The failure-handling policy stopped this stage.")
            continue
        dependencies = [rows[key] for key in spec.dependencies]
        if spec.adapter == "package":
            scans = [item for item in graph.stages if item.adapter == "scan"]
            if any(rows[item.id].status not in TERMINAL for item in scans):
                continue
            if any(rows[item.id].status == "blocked" or (
                rows[item.id].status != "succeeded" and scanner_required(item, policy)
            ) for item in scans):
                set_stage(db, run, row, "blocked", "Mandatory scan coverage or severity policy blocked packaging.")
                continue
        prior_stages = [rows[item.id] for item in graph.stages if item.phase < spec.phase and specs[item.id].adapter != "unavailable"]
        if any(item.status not in TERMINAL for item in prior_stages):
            continue
        if any(item.status in FAILED for item in prior_stages) and (spec.condition != "always" or spec.adapter in {"package", "deploy"} or policy.stop_on_failure):
            set_stage(db, run, row, "blocked", "Stopped because a previous stage failed.")
            continue
        if any(item.status not in TERMINAL for item in dependencies):
            continue
        if spec.condition == "on_success" and any(item.status != "succeeded" for item in dependencies):
            set_stage(db, run, row, "blocked", "A required dependency did not succeed.")
            continue
        set_stage(db, run, row, "queued")
    if all(row.status in TERMINAL for row in rows.values()):
        for status in ("failed", "timed_out", "blocked"):
            if any(row.status == status for row in rows.values()):
                set_run(db, run, status, f"At least one stage is {status.replace('_', ' ')}.")
                return
        set_run(db, run, "succeeded")
    elif any(row.status == "running" for row in rows.values()):
        set_run(db, run, "running")
    elif any(row.status in {"queued", "preparing"} for row in rows.values()):
        set_run(db, run, "running" if run.started_at else "queued")
    elif any(row.status == "waiting_for_approval" for row in rows.values()):
        set_run(db, run, "waiting_for_approval", "An administrator must approve the remaining stages.")
