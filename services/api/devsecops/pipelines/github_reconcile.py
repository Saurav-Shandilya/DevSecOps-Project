"""Reconcile real GitHub attempts into the execution ledger from the private broker."""

import asyncio
import base64
import hashlib
import io
import json
import logging
import re
import zipfile
from contextlib import suppress
from datetime import datetime, timedelta
from xml.etree import ElementTree

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from ..agents.contracts import identifier, redact
from ..db import engine
from ..errors import Problem
from ..repositories.connections import sealed_item
from ..repositories.internal import call
from ..scanning.catalog import SEVERITIES
from ..scanning.ingest import ScanOutput, record
from ..scanning.policy import inherited
from .github_models import GitHubExecution, WorkflowRevision
from .github_workflow import SCANNER_IMAGES
from .graph import Graph, Policy, scanner_required
from .models import Artifact, Attempt, ExecutionPolicy, Log, Result, Run, Version, Worker
from .state import TERMINAL, emit, now, scope_for, set_run, set_stage, stages_for

logger = logging.getLogger(__name__)
SUBMITTED = timedelta(minutes=10)
POLL_INTERVAL = timedelta(seconds=15)
MAX_EVIDENCE = 2 * 1024 * 1024
CONTROL = re.compile(r"[\x00-\x08\x0b-\x1f\x7f-\x9f\u202a-\u202e\u2066-\u2069]")
CONCLUSIONS = {"success": "succeeded", "cancelled": "canceled", "timed_out": "timed_out", "skipped": "skipped"}


def timestamp(value):
    return datetime.fromisoformat(value) if value else None


def status_for(data):
    if data["status"] == "completed":
        return CONCLUSIONS.get(data["conclusion"], "failed")
    return "running" if data["status"] == "in_progress" else "queued"


def jobs_view(rows):
    return {row["name"]: {**row, "runner_name": identifier(row["runner_name"]),
                          "runner_group_name": identifier(row["runner_group_name"]),
                          "steps": [{**step, "name": identifier(step["name"]) or "GitHub step"}
                                    for step in row["steps"]]} for row in rows}


def remote(db, run, revision, operation, **kwargs):
    auth = db.scalar(text("SELECT public.github_execution_source(:target, :action)"),
                     {"target": run.id, "action": operation in {"retry", "rerun", "cancel"}})
    if not auth or not auth["allowed"] or auth["revoked"] or not auth["credential"]:
        raise Problem(403, "github_authorization_revoked", "GitHub execution authorization was revoked.")
    return call("source", "/v1/github-actions", {
        "operation": operation, "path": revision.repository_name, "repository_id": int(revision.external_repository_id),
        "branch": run.source["branch"], "commit": run.source["commit_sha"], "blob": revision.blob,
        "credential": {"binding": sealed_item("integration", run.organization_id, revision.connection_id),
                       "envelope": auth["credential"]}, **kwargs,
    }, identity="EXECUTION_SOURCE_TOKEN")


def current_policy(db, run):
    row = db.scalar(select(ExecutionPolicy).where(ExecutionPolicy.project_id == run.project_id,
                    ExecutionPolicy.organization_id == run.organization_id)
                    .order_by(ExecutionPolicy.number.desc()).limit(1))
    return inherited(db, run.organization_id, Policy.model_validate(row.rules) if row else Policy())


def mark_failure(db, run, tracking, reason):
    tracking.next_poll_at = None
    tracking.action = None
    set_run(db, run, "blocked", reason)
    for stage in stages_for(db, run).values():
        if stage.status not in TERMINAL:
            set_stage(db, run, stage, "blocked", reason)


def claim():
    with Session(engine()) as db, db.begin():
        row = db.scalar(select(GitHubExecution).where(GitHubExecution.next_poll_at <= now())
                        .order_by(GitHubExecution.next_poll_at).with_for_update(skip_locked=True).limit(1))
        if row is None:
            return None
        dispatch = row.dispatch_started_at is None and row.provider_run_id is None
        if dispatch:
            row.dispatch_started_at = now()
        action = None
        if row.action and not row.action.get("sent"):
            action = row.action["operation"]
            row.action = {**row.action, "sent": True}
        row.next_poll_at = now() + timedelta(minutes=3)
        return row.run_id, dispatch, action


def bound(detail, run, revision):
    if (detail["head_sha"], detail["head_branch"], detail["blob"]) != (
        run.source["commit_sha"], run.source["branch"], revision.blob,
    ):
        raise Problem(409, "github_provenance_mismatch", "GitHub returned a different commit, branch or workflow revision.")


def archive_member(raw, expected):
    if len(raw) > MAX_EVIDENCE:
        raise ValueError("archive limit")
    with zipfile.ZipFile(io.BytesIO(raw)) as archive:
        entries = archive.infolist()
        if len(entries) > 100 or sum(item.file_size for item in entries) > MAX_EVIDENCE:
            raise ValueError("archive expansion limit")
        candidates = [item for item in entries if item.filename == expected]
        if len(candidates) != 1 or candidates[0].is_dir():
            raise ValueError("report path not unique")
        return archive.read(candidates[0])


def junit_summary(raw):
    if len(raw) > 512_000 or b"<!" in raw or b"\x00" in raw:
        raise ValueError("unsupported test report")
    doc = ElementTree.fromstring(raw)
    if doc.tag not in {"testsuite", "testsuites"}:
        raise ValueError("unsupported test report")
    cases = list(doc.iter("testcase"))
    if not 0 < len(cases) <= 100_000:
        raise ValueError("unsupported test report")
    failed = sum(item.find("failure") is not None or item.find("error") is not None for item in cases)
    skipped = sum(item.find("skipped") is not None and item.find("failure") is None and item.find("error") is None
                  for item in cases)
    return {"framework": "JUnit XML", "passed": len(cases) - failed - skipped, "failed": failed,
            "skipped": skipped, "details": []}


def artifact_data(db, run, workflow, detail, stage, artifacts):
    expected = f"devsecops-{detail['run_attempt']}-{stage.id}"
    matches = [item for item in artifacts if item["name"] == expected]
    if len(matches) != 1 or not 0 < matches[0]["size_in_bytes"] <= MAX_EVIDENCE:
        raise ValueError("report artifact missing or too large")
    metadata = matches[0]
    raw = base64.b64decode(remote(db, run, workflow, "artifact", run_id=detail["id"],
                                  object_id=metadata["id"])["content"], validate=True)
    digest = hashlib.sha256(raw).hexdigest()
    if len(raw) > MAX_EVIDENCE or metadata["digest"] and metadata["digest"] != f"sha256:{digest}":
        raise ValueError("artifact digest mismatch")
    return metadata, raw, digest


def collect(db, run, workflow, detail, row, spec, attempt, job, artifacts):
    result = {}
    if spec.adapter in {"build", "test", "checkout"}:
        try:
            payload = remote(db, run, workflow, "job_log", run_id=detail["id"], object_id=job["id"])
            raw = base64.b64decode(payload["content"], validate=True).decode(errors="replace")
            for line in raw.splitlines()[-300:]:
                safe = redact(CONTROL.sub("", line))[:4000]
                sequence = emit(db, run, "stage.log", stage=row.key, attempt=attempt.number, level="info", text=safe)
                db.add(Log(**scope_for(run), stage_id=row.id, attempt_id=attempt.id,
                           sequence=sequence, level="info", text=safe))
            result["logs"] = "available"
        except Problem:
            result["logs"] = "unavailable"
    if spec.adapter == "scan":
        scan = ScanOutput(scanner=spec.scanner, status="failed", reason="protocol")
        try:
            _, raw, _ = artifact_data(db, run, workflow, detail, spec, artifacts)
            filename = "sbom.cdx.json" if spec.scanner == "syft" else "report.json"
            report = archive_member(raw, filename).decode()
            if job["conclusion"] != "success":
                raise ValueError("scanner did not complete successfully")
            manifest = json.loads(archive_member(raw, "manifest.json"))
            _, version = SCANNER_IMAGES[spec.scanner]
            if manifest["scanner"] != spec.scanner or manifest["version"] != version:
                raise ValueError("unexpected scanner provenance")
            database = None
            if spec.scanner in {"trivy", "grype"}:
                advisory = json.loads(archive_member(raw, "db-version.json"))
                database = advisory.get("VulnerabilityDB", {}).get("UpdatedAt") if spec.scanner == "trivy" else advisory.get("built")
            scan = ScanOutput(scanner=spec.scanner, status="completed", report=report, version=version,
                              image_digest=manifest["image_digest"], ruleset="managed-github-v1" if spec.scanner != "semgrep" else "registry-default",
                              database_updated_at=database)
        except (Problem, ValueError, KeyError, TypeError, zipfile.BadZipFile, RuntimeError):
            pass
        recorded = record(db, run, row, attempt, scan)
        result["report"] = recorded.status
        emit(db, run, "stage.scan", stage=row.key, scanner=spec.scanner, report_id=str(recorded.id),
             report_status=recorded.status, findings=sum(recorded.counts.values()), critical=recorded.counts.get("critical", 0))
        policy = Policy.model_validate(run.policy)
        if recorded.status != "completed":
            set_stage(db, run, row, "blocked" if scanner_required(spec, policy) else "failed", recorded.detail)
        elif policy.severity_threshold and any(count and SEVERITIES.get(key, 0) >= SEVERITIES[policy.severity_threshold]
                                               for key, count in recorded.counts.items()):
            set_stage(db, run, row, "blocked", "A scanner finding met the configured severity threshold.")
    elif (spec.adapter == "build" and spec.output and spec.output != "."
          or spec.adapter == "test" and spec.report_format == "junit" or spec.adapter == "package"):
        try:
            metadata, raw, digest = artifact_data(db, run, workflow, detail, spec, artifacts)
            if spec.adapter == "test":
                summary = junit_summary(archive_member(raw, ".devsecops-junit.xml"))
                db.add(Result(**scope_for(run), stage_id=row.id, attempt_id=attempt.id, summary=summary))
                emit(db, run, "stage.tests", stage=row.key, passed=summary["passed"], failed=summary["failed"])
                result["report"] = "available"
            elif spec.adapter == "package":
                manifest = json.loads(archive_member(raw, "inventory.json"))
                allowed = {item["id"]: item for item in artifacts}
                items = manifest["artifacts"]
                if not isinstance(items, list) or not all(isinstance(item, dict) and item.get("id") in allowed
                     and all(item.get(field) == allowed[item["id"]].get(field) for field in ("name", "digest", "size_in_bytes"))
                     for item in items):
                    raise ValueError("invalid package inventory")
                result["artifact"] = "inventory-verified"
            else:
                artifact = Artifact(**scope_for(run), stage_id=row.id, attempt_id=attempt.id,
                                    filename=f"{row.key}.zip", kind="build_output", size=len(raw), sha256=digest,
                                    expires_at=timestamp(metadata["expires_at"]), storage_key=digest, local_bytes=raw)
                db.add(artifact)
                db.flush()
                emit(db, run, "stage.artifact", stage=row.key, artifact_id=str(artifact.id), artifact_kind=artifact.kind)
                result["artifact"] = "available"
        except (Problem, ValueError, KeyError, TypeError, zipfile.BadZipFile, RuntimeError, ElementTree.ParseError):
            result["report" if spec.adapter == "test" else "artifact"] = "unavailable"
    return result


def projection(db, run, tracking, workflow, detail):
    attempt_number = detail["run_attempt"]
    if tracking.provider_attempt and attempt_number < tracking.provider_attempt:
        return
    if tracking.provider_attempt != attempt_number:
        tracking.evidence = {}
    tracking.provider_attempt = attempt_number
    specs = {item.id: item for item in Graph.model_validate(db.get(Version, run.pipeline_version_id).graph).stages}
    jobs = jobs_view([job for job in detail["jobs"] if job["name"] in specs])
    previous = tracking.jobs
    tracking.jobs = jobs
    if previous != jobs:
        emit(db, run, "github.jobs_synchronized", attempt=attempt_number)
    stages = stages_for(db, run)
    for key, row in stages.items():
        job = jobs.get(key)
        if job and not tracking.evidence.get(key):
            phase = status_for(job)
            row.attempt_count = attempt_number
            row.started_at = timestamp(job["started_at"])
            set_stage(db, run, row, phase, f"GitHub job conclusion: {identifier(job['conclusion']) or 'unknown'}."
                      if phase in {"failed", "timed_out", "canceled"} else None)
            row.completed_at = timestamp(job["completed_at"]) if phase in TERMINAL else None
    if detail["status"] != "completed":
        set_run(db, run, status_for(detail))
        run.started_at = timestamp(detail["run_started_at"])
        return
    if not tracking.evidence.get("artifacts"):
        artifacts = remote(db, run, workflow, "artifacts", run_id=detail["id"])["items"]
        tracking.evidence = {**tracking.evidence, "artifacts": {"items": artifacts}}
    else:
        artifacts = tracking.evidence["artifacts"]["items"]
    remaining = [key for key in jobs if key not in tracking.evidence]
    if remaining:
        key = remaining[0]
        job, row, spec = jobs[key], stages[key], specs[key]
        scoped = scope_for(run)
        worker = db.scalar(select(Worker).where(Worker.profile == "github-actions").limit(1))
        if worker is None:
            # This identity is an evidence writer. No runner enrollment or lease token is issued for it.
            lock = db.execute(text("SELECT pg_advisory_xact_lock(2071327551)"))
            lock.close()
            worker = db.scalar(select(Worker).where(Worker.profile == "github-actions").limit(1))
            if worker is None:
                worker = Worker(identity="GitHub Actions reconciler", profile="github-actions",
                                token_digest=hashlib.sha256(b"github-actions-evidence-only").hexdigest(),
                                expires_at=now(), last_seen_at=now())
                db.add(worker)
                db.flush()
        attempt = Attempt(**scoped, stage_id=row.id, number=attempt_number, status=row.status,
                          worker_id=worker.id, lease_digest=worker.token_digest, lease_until=now(), next_log=0,
                          created_at=row.started_at or now(), finished_at=row.completed_at or now(), reason=row.failure)
        db.add(attempt)
        db.flush()
        evidence = collect(db, run, workflow, detail, row, spec, attempt, job, artifacts)
        attempt.status, attempt.reason = row.status, row.failure
        tracking.evidence = {**tracking.evidence, key: {"collected": True, **evidence}}
        emit(db, run, "github.evidence_synchronized", stage=key, attempt=attempt_number, status=row.status)
        if len(remaining) > 1:
            tracking.next_poll_at = now() + timedelta(seconds=2)
            return
    policy = Policy.model_validate(run.policy)
    for key, row in stages.items():
        if key not in jobs and key not in workflow.unavailable:
            set_stage(db, run, row, "blocked" if not specs[key].optional or scanner_required(specs[key], policy) else "skipped",
                      "GitHub did not report this job for the current attempt.")
    status = status_for(detail)
    if run.policy != current_policy(db, run).model_dump():
        status = "blocked"
    if status == "succeeded" and any(stage.status in {"failed", "blocked"} for stage in stages.values()):
        status = "blocked"
    reason = "GitHub Actions completed with missing or failed evidence or a failed job." if status != "succeeded" else None
    set_run(db, run, status if status != "skipped" else "blocked", reason)
    run.started_at = timestamp(detail["run_started_at"])
    run.completed_at = timestamp(detail["updated_at"]) or now()
    if tracking.action is None:
        tracking.next_poll_at = None


def tick():
    claimed = claim()
    if claimed is None:
        return False
    run_id, dispatch, action = claimed
    with Session(engine()) as db, db.begin():
        run = db.scalar(select(Run).where(Run.id == run_id).with_for_update())
        tracking = db.scalar(select(GitHubExecution).where(GitHubExecution.run_id == run_id).with_for_update())
        workflow = db.get(WorkflowRevision, tracking.workflow_id)
        tracking.next_poll_at = now() + POLL_INTERVAL
        try:
            if (dispatch or action in {"retry", "rerun"}) and current_policy(db, run).model_dump() != run.policy:
                raise Problem(409, "github_policy_changed", "Execution policy changed before the GitHub request.")
            if dispatch:
                data = remote(db, run, workflow, "dispatch", request_id=str(run.id), environment=run.source["environment"])
                tracking.provider_run_id = data["run_id"]
                set_run(db, run, "preparing")
                emit(db, run, "github.dispatch_submitted", run_id=tracking.provider_run_id)
            elif not tracking.provider_run_id:
                candidates = remote(db, run, workflow, "discover", request_id=str(run.id))["items"]
                if len(candidates) == 1:
                    tracking.provider_run_id = candidates[0]["id"]
                elif len(candidates) > 1 or now() - tracking.dispatch_started_at > SUBMITTED:
                    mark_failure(db, run, tracking, "GitHub dispatch could not be uniquely reconciled. Review GitHub before starting another run.")
            else:
                if action:
                    remote(db, run, workflow, action, run_id=tracking.provider_run_id)
                    tracking.action = {**tracking.action, "submitted_at": now().isoformat()}
                    emit(db, run, "github.action_submitted", action=action)
                detail = remote(db, run, workflow, "run", run_id=tracking.provider_run_id)
                pending = tracking.action
                if pending:
                    if detail["run_attempt"] > (pending["attempt"] or 0) or (
                        pending["operation"] == "cancel" and detail["status"] == "completed"
                    ):
                        tracking.action = None
                    elif now() - timestamp(pending.get("submitted_at") or pending["queued_at"]) > SUBMITTED:
                        tracking.action = None
                        emit(db, run, "github.action_unconfirmed", action=pending["operation"])
                bound(detail, run, workflow)
                projection(db, run, tracking, workflow, detail)
            tracking.failures = 0
        except Problem as error:
            tracking.failures += 1
            if error.status in {403, 409, 422} or tracking.failures >= 8:
                mark_failure(db, run, tracking, error.title if error.status in {403, 409, 422} else
                             "GitHub Actions reconciliation failed repeatedly. Inspect the GitHub run before retrying.")
            else:
                tracking.next_poll_at = now() + timedelta(seconds=min(600, 15 * 2 ** tracking.failures))
                emit(db, run, "github.sync_delayed", reason=error.code)
    return True


async def reconcile_loop():
    while True:
        try:
            busy = await asyncio.to_thread(tick)
        except Exception as error:
            logger.error("GitHub reconciliation error type=%s", type(error).__name__)
            busy = False
        await asyncio.sleep(1 if busy else 4)


async def startup(app):
    app.state.github_reconciler = asyncio.create_task(reconcile_loop())


async def shutdown(app):
    app.state.github_reconciler.cancel()
    with suppress(asyncio.CancelledError):
        await app.state.github_reconciler
