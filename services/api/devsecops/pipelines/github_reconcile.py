"""Reconcile real GitHub attempts into the execution ledger from the private broker."""

import asyncio
import base64
import hashlib
import io
import json
import logging
import re
import stat
import zipfile
from contextlib import suppress
from datetime import datetime, timedelta
from pathlib import PurePosixPath
from xml.etree import ElementTree

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from ..agents.contracts import identifier, redact
from ..db import engine
from ..errors import Problem
from ..remediation.verification import finish_verification
from ..repositories.connections import sealed_item
from ..repositories.internal import call
from ..scanning.catalog import SEVERITIES
from ..scanning.ingest import ScanOutput, record
from ..scanning.parsers import InvalidReport, parse_spdx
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
    if not value:
        return None
    if isinstance(value, str) and value.endswith("Z"):
        value = value[:-1] + "+00:00"
    return datetime.fromisoformat(value)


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
        row = db.scalar(select(GitHubExecution).where(
            GitHubExecution.next_poll_at <= now(),
            (GitHubExecution.rate_limited_until.is_(None) | (GitHubExecution.rate_limited_until <= now())),
        ).order_by(GitHubExecution.next_poll_at).with_for_update(skip_locked=True).limit(1))
        if row is None:
            return None
        run = db.get(Run, row.run_id)
        dispatch = (
            row.dispatch_started_at is None and row.provider_run_id is None
            and (run is None or run.trigger not in {"push", "pull_request"})
        )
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


def _safe_zip_entry(entry: zipfile.ZipInfo) -> None:
    if entry.is_dir():
        return
    if stat.S_ISLNK(entry.external_attr >> 16):
        raise ValueError("symlinks disallowed in artifacts")
    parts = PurePosixPath(entry.filename).parts
    if entry.filename.startswith("/") or "\\" in entry.filename or ".." in parts:
        raise ValueError("path traversal in archive")
    if entry.file_size > MAX_EVIDENCE:
        raise ValueError("archive entry limit")
    if entry.compress_size > 0 and entry.file_size / entry.compress_size > 200:
        raise ValueError("archive compression ratio limit")


def archive_member(raw: bytes, expected: str) -> bytes:
    if len(raw) > MAX_EVIDENCE:
        raise ValueError("archive limit")
    with zipfile.ZipFile(io.BytesIO(raw)) as archive:
        entries = archive.infolist()
        if len(entries) > 100 or sum(item.file_size for item in entries) > MAX_EVIDENCE:
            raise ValueError("archive expansion limit")
        for item in entries:
            _safe_zip_entry(item)
        candidates = [item for item in entries if item.filename == expected and not item.is_dir()]
        if len(candidates) != 1:
            raise ValueError("report path not unique")
        return archive.read(candidates[0])


def archive_optional_member(raw: bytes, candidates: tuple[str, ...]) -> tuple[str, bytes] | None:
    if len(raw) > MAX_EVIDENCE:
        raise ValueError("archive limit")
    with zipfile.ZipFile(io.BytesIO(raw)) as archive:
        entries = archive.infolist()
        if len(entries) > 100 or sum(item.file_size for item in entries) > MAX_EVIDENCE:
            raise ValueError("archive expansion limit")
        for item in entries:
            _safe_zip_entry(item)
        for expected in candidates:
            found = [item for item in entries if item.filename == expected and not item.is_dir()]
            if len(found) == 1:
                return expected, archive.read(found[0])
    return None


def junit_summary(raw: bytes) -> dict:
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


def coverage_summary(raw: bytes, filename: str) -> dict | None:
    if len(raw) > 1_024_000 or b"\x00" in raw:
        return None
    if filename.endswith(".xml"):
        if b"<!" in raw:
            return None
        doc = ElementTree.fromstring(raw)
        if doc.tag != "coverage":
            return None
        line_rate = doc.attrib.get("line-rate")
        branch_rate = doc.attrib.get("branch-rate")
        lines_covered = doc.attrib.get("lines-covered")
        lines_valid = doc.attrib.get("lines-valid")
        return {
            "format": "cobertura",
            "line_percent": round(float(line_rate) * 100, 2) if line_rate else None,
            "branch_percent": round(float(branch_rate) * 100, 2) if branch_rate else None,
            "lines_covered": int(lines_covered) if lines_covered and lines_covered.isdigit() else None,
            "lines_total": int(lines_valid) if lines_valid and lines_valid.isdigit() else None,
        }
    if filename.endswith(".json"):
        data = json.loads(raw)
        total = data.get("total") if isinstance(data, dict) else None
        if isinstance(total, dict) and "lines" in total:
            lines = total["lines"]
            return {
                "format": "istanbul",
                "line_percent": float(lines.get("pct", 0)),
                "lines_covered": int(lines.get("covered", 0)),
                "lines_total": int(lines.get("total", 0)),
            }
    if filename.endswith(".out"):
        lines = raw.decode(errors="replace").splitlines()
        if not lines or not lines[0].startswith("mode:"):
            return None
        total_stmts = covered_stmts = 0
        for row in lines[1:]:
            parts = row.split()
            if len(parts) == 3 and parts[1].isdigit() and parts[2].isdigit():
                stmts, count = int(parts[1]), int(parts[2])
                total_stmts += stmts
                if count > 0:
                    covered_stmts += stmts
        if total_stmts > 0:
            return {
                "format": "go_cover",
                "line_percent": round(100.0 * covered_stmts / total_stmts, 2),
                "lines_covered": covered_stmts,
                "lines_total": total_stmts,
            }
    return None


def artifact_data(db, run, workflow, detail, key_suffix, artifacts):
    expected = f"devsecops-{detail['run_attempt']}-{key_suffix}"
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


def _store_artifact(db, run, row, attempt, metadata, kind: str, filename: str, raw: bytes) -> Artifact:
    digest = hashlib.sha256(raw).hexdigest()
    expires = timestamp(metadata.get("expires_at")) or (now() + timedelta(days=7))
    artifact = Artifact(**scope_for(run), stage_id=row.id, attempt_id=attempt.id,
                        filename=filename, kind=kind, size=len(raw), sha256=digest,
                        expires_at=expires, storage_key=digest, local_bytes=raw)
    db.add(artifact)
    db.flush()
    emit(db, run, "stage.artifact", stage=row.key, artifact_id=str(artifact.id), artifact_kind=artifact.kind)
    return artifact


ERROR_LOG_LINE = re.compile(r"\b(error|failed|fatal|exception|traceback)\b|##\[error\]", re.I)


def _ingest_job_logs(db, run, workflow, detail, row, attempt, job) -> str:
    if not job.get("id"):
        return "unavailable"
    try:
        payload = remote(db, run, workflow, "job_log", run_id=detail["id"], object_id=job["id"])
        raw = base64.b64decode(payload["content"], validate=True).decode(errors="replace")
        for line in raw.splitlines()[-300:]:
            safe = redact(CONTROL.sub("", line))[:4000]
            log_level = "error" if ERROR_LOG_LINE.search(safe) else "info"
            sequence = emit(db, run, "stage.log", stage=row.key, stage_id=str(row.id),
                            attempt=attempt.number, attempt_id=str(attempt.id), level=log_level, text=safe)
            db.add(Log(**scope_for(run), stage_id=row.id, attempt_id=attempt.id,
                       sequence=sequence, level=log_level, text=safe))
        return "available"
    except Problem as err:
        return "delayed" if err.code == "github_logs_delayed" else "unavailable"


def collect(db, run, workflow, detail, row, spec, attempt, job, artifacts):
    if row.status in {"skipped", "canceled"} or job.get("conclusion") in {"skipped", "cancelled"}:
        return {"logs": "skipped", "report": "skipped"}
    result = {}
    if spec.adapter != "unavailable":
        result["logs"] = _ingest_job_logs(db, run, workflow, detail, row, attempt, job)
    if spec.adapter == "scan":
        scan = ScanOutput(scanner=spec.scanner, status="failed", reason="protocol")
        try:
            metadata, raw, _ = artifact_data(db, run, workflow, detail, spec.id, artifacts)
            manifest = json.loads(archive_member(raw, "manifest.json"))
            _, version = SCANNER_IMAGES[spec.scanner]
            if manifest["scanner"] != spec.scanner or manifest["version"] != version:
                raise ValueError("unexpected scanner provenance")
            subject_digest = manifest.get("subject_digest") or ""
            if spec.scanner == "syft":
                report = archive_member(raw, "sbom.cdx.json").decode()
                spdx_raw = archive_member(raw, "sbom.spdx.json")
                parse_spdx(json.loads(spdx_raw.decode()))
                _store_artifact(db, run, row, attempt, metadata, "sbom_spdx", f"{row.key}.spdx.json", spdx_raw)
            else:
                found = archive_optional_member(raw, ("report.json", "report.sarif"))
                if not found:
                    raise ValueError("missing scanner report")
                report = found[1].decode()
                if spec.scanner in {"trivy-image", "grype-image"}:
                    img_meta_pair = archive_optional_member(raw, ("image-metadata.json",))
                    if img_meta_pair:
                        img_meta = json.loads(img_meta_pair[1].decode())
                        if subject_digest and img_meta.get("image_digest") != subject_digest:
                            raise ValueError("image metadata digest mismatch")
                        _store_artifact(db, run, row, attempt, metadata, "image_metadata",
                                        f"{row.key}-image-metadata.json", img_meta_pair[1])
            database = None
            if spec.scanner in {"trivy", "trivy-image", "grype", "grype-image"}:
                advisory = json.loads(archive_member(raw, "db-version.json"))
                database = (advisory.get("VulnerabilityDB", {}).get("UpdatedAt")
                            if spec.scanner.startswith("trivy") else advisory.get("built"))
            scan = ScanOutput(
                scanner=spec.scanner, status="completed", report=report, version=version,
                image_digest=manifest["image_digest"], subject_digest=subject_digest,
                ruleset="managed-github-v1" if spec.scanner != "semgrep" else "registry-default",
                database_updated_at=database,
            )
        except (Problem, ValueError, KeyError, TypeError, zipfile.BadZipFile, RuntimeError, InvalidReport):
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
    elif spec.adapter == "test":
        summary = None
        if spec.report_format == "junit":
            try:
                _, raw, _ = artifact_data(db, run, workflow, detail, spec.id, artifacts)
                summary = junit_summary(archive_member(raw, ".devsecops-junit.xml"))
            except (Problem, ValueError, KeyError, TypeError, zipfile.BadZipFile, RuntimeError, ElementTree.ParseError):
                result["report"] = "unavailable"
        cov_data = None
        try:
            _, cov_raw, _ = artifact_data(db, run, workflow, detail, f"{spec.id}-coverage", artifacts)
            found = archive_optional_member(cov_raw, ("coverage.xml", "coverage/coverage-summary.json", "cover.out"))
            if found:
                cov_data = coverage_summary(found[1], found[0])
        except (Problem, ValueError, KeyError, TypeError, zipfile.BadZipFile, RuntimeError, ElementTree.ParseError):
            pass
        if summary:
            if cov_data:
                summary["coverage"] = cov_data
            db.add(Result(**scope_for(run), stage_id=row.id, attempt_id=attempt.id, summary=summary))
            emit(db, run, "stage.tests", stage=row.key, passed=summary["passed"], failed=summary["failed"])
            result["report"] = "available"
    elif spec.adapter == "package":
        try:
            metadata, raw, _ = artifact_data(db, run, workflow, detail, spec.id, artifacts)
            manifest = json.loads(archive_member(raw, "inventory.json"))
            allowed = {item["id"]: item for item in artifacts}
            items = manifest["artifacts"]
            if not isinstance(items, list) or not all(isinstance(item, dict) and item.get("id") in allowed
                 and all(item.get(field) == allowed[item["id"]].get(field) for field in ("name", "digest", "size_in_bytes"))
                 for item in items):
                raise ValueError("invalid package inventory")
            _store_artifact(db, run, row, attempt, metadata, "execution_summary", f"{row.key}-inventory.json", raw)
            result["artifact"] = "inventory-verified"
        except (Problem, ValueError, KeyError, TypeError, zipfile.BadZipFile, RuntimeError):
            result["artifact"] = "unavailable"
    elif spec.adapter == "deploy":
        try:
            metadata, raw, _ = artifact_data(db, run, workflow, detail, spec.id, artifacts)
            report_bytes = archive_member(raw, "deployment-report.json")
            report_json = json.loads(report_bytes.decode())
            if report_json.get("commit_sha") != run.source["commit_sha"]:
                raise ValueError("deployment report commit mismatch")
            _store_artifact(db, run, row, attempt, metadata, "deployment_report",
                            f"{row.key}-report.json", report_bytes)
            result["deployment_report"] = "available"
        except (Problem, ValueError, KeyError, TypeError, zipfile.BadZipFile, RuntimeError):
            result["deployment_report"] = "unavailable"
    elif spec.adapter == "build" and spec.output and spec.output != ".":
        try:
            metadata, raw, digest = artifact_data(db, run, workflow, detail, spec.id, artifacts)
            _store_artifact(db, run, row, attempt, metadata, "build_output", f"{row.key}.zip", raw)
            result["artifact"] = "available"
        except (Problem, ValueError, KeyError, TypeError, zipfile.BadZipFile, RuntimeError):
            result["artifact"] = "unavailable"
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
        delayed_info = {
            key: {"logs": "delayed"}
            for key in jobs
            if specs[key].adapter in {"build", "test", "checkout", "deploy"} and not tracking.evidence.get(key)
        }
        if delayed_info:
            tracking.evidence = {**tracking.evidence, **delayed_info}
        set_run(db, run, status_for(detail))
        run.started_at = timestamp(detail["run_started_at"])
        return
    if not tracking.evidence.get("artifacts"):
        artifacts = remote(db, run, workflow, "artifacts", run_id=detail["id"])["items"]
        tracking.evidence = {**tracking.evidence, "artifacts": {"items": artifacts}}
    else:
        artifacts = tracking.evidence["artifacts"]["items"]
    remaining = [key for key in jobs if not (tracking.evidence.get(key) or {}).get("collected")]
    if remaining:
        key = remaining[0]
        job, row, spec = jobs[key], stages[key], specs[key]
        scoped = scope_for(run)
        worker = db.scalar(select(Worker).where(Worker.profile == "github-actions").limit(1))
        if worker is None:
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
    finish_verification(db, run)
    if tracking.action is None:
        tracking.next_poll_at = None


def _rate_limit_wait(error: Problem) -> int:
    for issue in error.issues or []:
        if issue.get("code") == "retry_after" and str(issue.get("message", "")).isdigit():
            return min(3600, max(15, int(issue["message"])))
    return 120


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
        tracking.rate_limited_until = None
        try:
            if (dispatch or action in {"retry", "rerun"}) and current_policy(db, run).model_dump() != run.policy:
                raise Problem(409, "github_policy_changed", "Execution policy changed before the GitHub request.")
            if dispatch:
                data = remote(db, run, workflow, "dispatch", request_id=str(run.id), environment=run.source["environment"])
                tracking.provider_run_id = data["run_id"]
                set_run(db, run, "preparing")
                emit(db, run, "github.dispatch_submitted", run_id=tracking.provider_run_id)
            elif not tracking.provider_run_id:
                req = str(run.id) if run.trigger in {"manual", "rerun", "remediation"} else None
                candidates = remote(db, run, workflow, "discover", request_id=req)["items"]
                if not req:
                    candidates = [
                        item for item in candidates
                        if item.get("head_sha") == run.source["commit_sha"]
                        and item.get("head_branch") == run.source["branch"]
                        and item.get("event") == run.trigger
                    ]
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
            if error.status == 429:
                wait = _rate_limit_wait(error)
                tracking.rate_limited_until = now() + timedelta(seconds=wait)
                tracking.next_poll_at = tracking.rate_limited_until
                emit(db, run, "github.rate_limited", retry_after_seconds=wait)
                return True
            tracking.failures += 1
            if error.status in {403, 409, 422} or tracking.failures >= 8:
                mark_failure(db, run, tracking, error.title if error.status in {403, 409, 422} else
                             "GitHub Actions reconciliation failed repeatedly. Inspect the GitHub run before retrying.")
            else:
                tracking.next_poll_at = now() + timedelta(seconds=min(600, 15 * 2 ** tracking.failures))
                emit(db, run, "github.sync_delayed", reason=error.code)
    return True


def reconcile_missed_runs() -> int:
    enrolled = 0
    with Session(engine()) as db, db.begin():
        targets = [dict(row) for row in db.scalars(text("SELECT public.github_active_projects_for_poll()")).all()]
        for target in targets:
            try:
                discovered = call("source", "/v1/github-actions", {
                    "operation": "discover",
                    "path": target["full_name"],
                    "repository_id": int(target["external_id"]),
                    "branch": target["branch"],
                    "credential": {
                        "binding": sealed_item("integration", target["organization_id"], target["connection_id"]),
                        "envelope": target["credential"],
                    },
                }, identity="EXECUTION_SOURCE_TOKEN")["items"]
            except Problem as err:
                if err.status == 429:
                    break
                continue
            for item in discovered[:10]:
                trig = item.get("event") if item.get("event") in {"push", "pull_request"} else "github"
                res = db.scalar(text(
                    "SELECT public.github_enroll_remote_run(:conn, :repo, :branch, :sha, :trig, :run_id, :attempt, NULL, :title, :ts)"
                ), {
                    "conn": target["connection_id"], "repo": target["external_id"],
                    "branch": item.get("head_branch"), "sha": item.get("head_sha"), "trig": trig,
                    "run_id": item.get("id"), "attempt": item.get("run_attempt", 1),
                    "title": item.get("display_title"),
                    "ts": timestamp(item.get("updated_at") or item.get("created_at")),
                })
                if res and res.get("status") == "enrolled":
                    enrolled += 1
    return enrolled


def backfill_missing_logs() -> int:
    synced = 0
    with Session(engine()) as db:
        run_ids = list(db.scalars(
            select(Run.id)
            .join(GitHubExecution, GitHubExecution.run_id == Run.id)
            .where(GitHubExecution.provider_run_id.is_not(None))
            .order_by(Run.created_at.desc())
            .limit(15)
        ))
    for run_id in run_ids:
        with Session(engine()) as db, db.begin():
            run = db.scalar(select(Run).where(Run.id == run_id).with_for_update())
            tracking = db.scalar(select(GitHubExecution).where(GitHubExecution.run_id == run_id).with_for_update())
            if not run or not tracking or not tracking.jobs or not tracking.provider_run_id:
                continue
            workflow = db.get(WorkflowRevision, tracking.workflow_id)
            if not workflow:
                continue
            specs = {item.id: item for item in Graph.model_validate(db.get(Version, run.pipeline_version_id).graph).stages}
            stages = stages_for(db, run)
            detail = {"id": tracking.provider_run_id}
            updated_evidence = dict(tracking.evidence or {})
            changed = False
            for key, job in tracking.jobs.items():
                row, spec = stages.get(key), specs.get(key)
                if not row or not spec or spec.adapter == "unavailable":
                    continue
                if (updated_evidence.get(key) or {}).get("logs") == "available":
                    continue
                existing_log = db.scalar(select(Log.id).where(Log.run_id == run.id, Log.stage_id == row.id).limit(1))
                if existing_log:
                    continue
                attempt = db.scalar(select(Attempt).where(Attempt.run_id == run.id, Attempt.stage_id == row.id)
                                    .order_by(Attempt.number.desc()).limit(1))
                if not attempt:
                    continue
                status = _ingest_job_logs(db, run, workflow, detail, row, attempt, job)
                if status == "available":
                    updated_evidence[key] = {**(updated_evidence.get(key) or {}), "logs": "available"}
                    changed = True
                    synced += 1
            if changed:
                tracking.evidence = updated_evidence
    return synced


async def reconcile_loop():
    try:
        await asyncio.to_thread(backfill_missing_logs)
    except Exception as error:
        logger.warning("GitHub log backfill skipped type=%s", type(error).__name__)
    ticks = 0
    while True:
        try:
            busy = await asyncio.to_thread(tick)
            ticks += 1
            if ticks >= 15:
                ticks = 0
                await asyncio.to_thread(reconcile_missed_runs)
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
