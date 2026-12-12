"""Private worker broker. Sandboxes receive neither broker tokens nor database credentials."""

import base64
import binascii
import hashlib
import json
import re
from contextlib import asynccontextmanager
from datetime import timedelta
from hmac import compare_digest
from secrets import token_urlsafe
from typing import Literal
from uuid import UUID

from fastapi import Request
from pydantic import Field
from redis.exceptions import RedisError
from sqlalchemy import delete, select, text
from sqlalchemy.exc import SQLAlchemyError

from ..errors import Problem, problem_response
from ..remediation.models import Attempt as RemediationAttempt
from ..remediation.verification import finish_verification
from ..repositories.connections import sealed_item
from ..repositories.internal import call, require_service, service_app
from ..scanning.catalog import SEVERITIES
from ..scanning.ingest import ScanOutput, record
from ..scanning.models import Finding
from ..scanning.policy import inherited
from ..security import DB, cache, digest
from .fixtures import archive
from .github_models import GitHubExecution
from .github_reconcile import shutdown, startup
from .graph import Contract, Graph, Policy, scanner_required
from .models import (
    Artifact,
    Attempt,
    ExecutionPolicy,
    Log,
    Result,
    Run,
    SecretLease,
    StageRun,
    Version,
    Worker,
)
from .service import fixture_matches
from .state import (
    WAKE_CHANNEL,
    advance,
    emit,
    locked_run,
    now,
    scope_for,
    set_run,
    set_stage,
    stages_for,
    wake,
)


@asynccontextmanager
async def lifespan(app):
    await startup(app)
    try:
        yield
    finally:
        await shutdown(app)


app = service_app("Execution worker broker")
app.router.lifespan_context = lifespan
LEASE_SECONDS = 45
SECRET_SECONDS = 35
SAFE_ARTIFACT = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,140}$")
CONTROL = re.compile(r"[\x00-\x08\x0b-\x1f\x7f-\x9f\u202a-\u202e\u2066-\u2069]")
MAX_FILE = 2 * 1024 * 1024
LOG_LIMIT = 600


class Enrollment(Contract):
    profile: Literal["trusted-fixture", "gvisor"]
    identity: str = Field(pattern=r"^[a-zA-Z0-9][a-zA-Z0-9_.-]{1,88}$")


class Lease(Contract):
    worker_id: UUID
    attempt_id: UUID
    token: str = Field(min_length=43, max_length=43)


class LogLine(Contract):
    level: Literal["info", "error"]
    text: str = Field(max_length=4000)


class Append(Lease):
    offset: int = Field(ge=0, le=100_000)
    lines: list[LogLine] = Field(min_length=1, max_length=30)


class TestSummary(Contract):
    framework: str = Field(max_length=50)
    passed: int = Field(ge=0, le=100_000)
    failed: int = Field(ge=0, le=100_000)
    skipped: int = Field(ge=0, le=100_000)
    seconds: float | None = Field(default=None, ge=0, le=3600)
    details: list[str] = Field(default_factory=list, max_length=40)
    coverage: float | None = Field(default=None, ge=0, le=100)


class Upload(Contract):
    filename: str = Field(max_length=145)
    kind: Literal["build_output", "test_report", "execution_summary"]
    data: str = Field(max_length=2_800_000)


class Finish(Lease):
    outcome: Literal["succeeded", "failed", "timed_out", "blocked"]
    failure: Literal["exit_code", "timeout", "setup", "archive", "artifact", "tests", "variables", "runner"] | None = None
    exit_code: int | None = Field(default=None, ge=0, le=255)
    artifacts: list[Upload] = Field(default_factory=list, max_length=3)
    tests: TestSummary | None = None
    scan: ScanOutput | None = None


@app.exception_handler(SQLAlchemyError)
async def database_error(request: Request, exc: SQLAlchemyError):
    return problem_response(request, Problem(503, "worker_database_unavailable", "Execution storage is temporarily unavailable."))


@app.middleware("http")
async def private_response(request: Request, call_next):
    response = await call_next(request)
    response.headers["Cache-Control"] = "no-store"
    return response


def authorize(db: DB, request: Request, key: UUID) -> Worker:
    token = request.headers.get("Authorization", "").removeprefix("Bearer ")
    worker = db.get(Worker, key)
    if not worker or len(token) != 43 or worker.expires_at <= now() or not compare_digest(worker.token_digest, digest(token)):
        raise Problem(401, "worker_session_required", "A current worker session is required.")
    return worker


def _spec(db: DB, run: Run, stage: StageRun):
    return next(item for item in Graph.model_validate(db.get(Version, run.pipeline_version_id).graph).stages
                if item.id == stage.key)


def _source_authorization(db: DB, run: Run) -> dict:
    return db.scalar(text("SELECT public.execution_source(:run)"), {"run": run.id}) or {}


def _values(db: DB, lease: SecretLease) -> list[dict]:
    return list(db.scalars(text("SELECT public.execution_values(:lease)"), {"lease": lease.id}))


def _current(db: DB, request: Request, body: Lease, *, check_source: bool = True, lock: bool = True):
    worker = authorize(db, request, body.worker_id)
    attempt = db.get(Attempt, body.attempt_id)
    if not attempt or attempt.worker_id != worker.id or not compare_digest(attempt.lease_digest, digest(body.token)):
        raise Problem(404, "lease_not_found", "The execution lease is unavailable.")
    run = locked_run(db, attempt.run_id) if lock else db.get(Run, attempt.run_id)
    db.refresh(attempt)
    stage = db.get(StageRun, attempt.stage_id)
    if attempt.status != "running" or attempt.lease_until <= now() or run.status != "running" or stage.status != "running":
        raise Problem(409, "lease_closed", "The execution lease has expired or been cancelled.")
    if check_source:
        source = _source_authorization(db, run)
        if not source.get("allowed") or source.get("revoked") or (run.source.get("connection_id") and not source.get("connection_id")):
            raise Problem(409, "execution_access_revoked", "Execution authorization was revoked.")
    return worker, attempt, run, stage


@app.get("/worker/v1/health")
def health():
    return {"status": "available"}


@app.post("/worker/v1/register")
def register(body: Enrollment, request: Request, db: DB):
    require_service(request, "FIXTURE_WORKER_TOKEN" if body.profile == "trusted-fixture" else "GVISOR_WORKER_TOKEN")
    secret = token_urlsafe(32)
    worker = Worker(identity=body.identity, profile=body.profile, token_digest=digest(secret),
                    expires_at=now() + timedelta(hours=4), last_seen_at=now())
    db.add(worker)
    db.flush()
    return {"worker_id": worker.id, "credential": secret, "expires_at": worker.expires_at}


def _finish(db: DB, run: Run, stage: StageRun, attempt: Attempt, status: str, reason: str | None) -> None:
    attempt.status, attempt.finished_at, attempt.reason = status, now(), reason
    spec = _spec(db, run, stage)
    policy = Policy.model_validate(run.policy)
    if run.status == "canceled":
        return
    retryable = status in {"failed", "timed_out"} and stage.attempt_count <= min(spec.retries, policy.max_retries)
    if retryable:
        set_stage(db, run, stage, "queued", reason)
        emit(db, run, "stage.retry_queued", stage=stage.key, previous_attempt=stage.attempt_count)
    else:
        set_stage(db, run, stage, status, reason)
    db.flush()
    advance(db, run)


def _reconcile(db: DB) -> None:
    stale = list(db.execute(select(Attempt.id, Attempt.run_id).where(
        Attempt.status == "running", Attempt.lease_until <= now(),
    ).order_by(Attempt.lease_until).limit(12)))
    for attempt_id, run_id in stale:
        run = db.scalar(select(Run).where(Run.id == run_id).with_for_update(skip_locked=True))
        if run is None:
            continue
        attempt = db.get(Attempt, attempt_id, populate_existing=True)
        if attempt.status != "running" or attempt.lease_until > now():
            continue
        stage = db.get(StageRun, attempt.stage_id)
        outcome = "canceled" if run.status == "canceled" else "failed"
        _finish(db, run, stage, attempt, outcome, "The worker lease expired before completion.")
    expired = select(Artifact.id).where(Artifact.expires_at <= now()).limit(20)
    db.execute(delete(Artifact).where(Artifact.id.in_(expired)))
    terminal = select(Run).join(RemediationAttempt, RemediationAttempt.validation_run_id == Run.id).where(
        Run.status.in_(("succeeded", "failed", "blocked", "canceled", "timed_out")),
        RemediationAttempt.verification.is_(None),
    ).with_for_update(of=Run, skip_locked=True).limit(6)
    for run in db.scalars(terminal):
        finish_verification(db, run)


def _security_policy_changed(db: DB, run: Run) -> bool:
    pinned = Policy.model_validate(run.policy)
    latest = db.scalar(select(ExecutionPolicy).where(
        ExecutionPolicy.organization_id == run.organization_id, ExecutionPolicy.project_id == run.project_id,
    ).order_by(ExecutionPolicy.number.desc()).limit(1))
    active = inherited(db, run.organization_id, Policy.model_validate(latest.rules) if latest else Policy())
    return any(
        getattr(pinned, field) != getattr(active, field)
        for field in ("required_scanners", "severity_threshold", "require_source_security", "require_container_security")
    )


def _claim(db: DB, worker: Worker) -> dict | None:
    is_fixture = Run.source["provider"].astext == "fixture"
    candidate = db.execute(select(Run, StageRun).join(StageRun, StageRun.run_id == Run.id).where(
        Run.status.in_(("queued", "running", "preparing")),
        is_fixture if worker.profile == "trusted-fixture" else ~is_fixture,
        StageRun.status == "queued",
        ~select(GitHubExecution.run_id).where(GitHubExecution.run_id == Run.id).exists(),
    ).order_by(Run.created_at, StageRun.created_at, StageRun.key)
        .with_for_update(of=Run, skip_locked=True).limit(1)).one_or_none()
    if not candidate:
        return None
    run, stage = candidate
    spec = _spec(db, run, stage)
    authorization = _source_authorization(db, run)
    if spec.adapter in {"scan", "package"} and _security_policy_changed(db, run):
        set_stage(db, run, stage, "blocked", "Security policy changed. Start an execution with the new policy.")
        db.flush()
        advance(db, run)
        return None
    if not authorization.get("allowed") or authorization.get("revoked") or (
        run.source.get("connection_id") and not authorization.get("connection_id")
    ):
        for row in stages_for(db, run).values():
            if row.status in {"pending", "queued", "waiting_for_approval", "preparing", "running"}:
                set_stage(db, run, row, "blocked", "Repository or project execution authorization was revoked.")
        set_run(db, run, "blocked", "Repository or project execution authorization was revoked.")
        return None
    token = token_urlsafe(32)
    stage.attempt_count += 1
    stage.started_at = stage.started_at or now()
    worker.last_seen_at = now()
    attempt = Attempt(**scope_for(run), stage_id=stage.id, number=stage.attempt_count, worker_id=worker.id,
                      status="running", lease_digest=digest(token), lease_until=now() + timedelta(seconds=LEASE_SECONDS),
                      next_log=0)
    db.add(attempt)
    set_stage(db, run, stage, "running")
    set_run(db, run, "running")
    db.flush()
    refs = {item["name"]: item["id"] for item in run.source["variable_versions"]}
    if spec.variables:
        db.add(SecretLease(**scope_for(run), stage_id=stage.id, attempt_id=attempt.id,
                          environment_id=run.environment_id, configuration_id=run.configuration_id,
                          audience=worker.id, purpose="build" if spec.adapter == "build" else "runtime",
                          versions=[refs[key] for key in spec.variables],
                          expires_at=now() + timedelta(seconds=SECRET_SECONDS)))
    return {"worker_id": worker.id, "attempt_id": attempt.id, "token": token, "stage": spec,
            "source": {**{key: run.source[key] for key in (
                "provider", "repository", "commit_sha", "external_repository_id", "branch",
            )}, **{key: run.source[key] for key in ("remediation_approval", "remediation_base") if key in run.source},
                "project_id": str(run.project_id), "organization_id": str(run.organization_id)},
            "lease_seconds": LEASE_SECONDS}


@app.post("/worker/v1/{key}/claim")
def claim(key: UUID, request: Request, db: DB):
    worker = authorize(db, request, key)
    try:
        cache().brpop(WAKE_CHANNEL, timeout=1)
    except RedisError:
        pass
    _reconcile(db)
    return {"job": _claim(db, worker)}


@app.post("/worker/v1/heartbeat")
def heartbeat(body: Lease, request: Request, db: DB):
    worker, attempt, run, _ = _current(db, request, body)
    secret = db.scalar(select(SecretLease).where(SecretLease.attempt_id == attempt.id))
    if secret and secret.redeemed_at:
        prior_deadline = secret.expires_at
        if prior_deadline <= now():
            raise Problem(409, "secret_lease_expired", "The variable lease expired.")
        values = _values(db, secret)
        if len(values) != len(secret.versions) or any(item["revoked"] or not item["envelope"] for item in values):
            raise Problem(409, "secret_lease_revoked", "The execution variables were revoked.")
        secret.expires_at = now() + timedelta(seconds=SECRET_SECONDS)
    elif secret:
        secret.expires_at = now() + timedelta(seconds=SECRET_SECONDS)
    worker.last_seen_at = now()
    attempt.lease_until = now() + timedelta(seconds=LEASE_SECONDS)
    return {"lease_seconds": SECRET_SECONDS if secret and secret.redeemed_at else LEASE_SECONDS, "execution": run.id}


@app.post("/worker/v1/source")
def source(body: Lease, request: Request, db: DB):
    worker, _, run, stage = _current(db, request, body, lock=False)
    spec = _spec(db, run, stage)
    if spec.adapter not in {"checkout", "build", "test", "scan"}:
        raise Problem(403, "source_denied", "The adapter does not need source access.")
    source_data = run.source
    authorization = _source_authorization(db, run)
    if source_data["provider"] == "fixture":
        graph = Graph(stages=[spec] * 8)  # Scope the fixture check to the leased stage.
        if worker.profile != "trusted-fixture" or not fixture_matches(source_data, graph):
            raise Problem(403, "fixture_denied", "The job does not match the enrolled fixture profile.")
        if approval := source_data.get("remediation_approval"):
            return call("remediation_writer", "/v1/archive", {
                "schema_version": "1", "fixture": source_data["external_repository_id"],
                "project_id": str(run.project_id), "organization_id": str(run.organization_id),
                "approval_id": approval, "commit": source_data["commit_sha"],
            }, identity="EXECUTION_SOURCE_TOKEN")
        return {"archive": base64.b64encode(archive(source_data["external_repository_id"], source_data["commit_sha"])).decode()}
    if worker.profile != "gvisor":
        raise Problem(403, "sandbox_required", "Source access requires an enrolled isolated worker.")
    credential = authorization["credential"]
    return call("source", "/v1/archive", {
        "operation": "repository", "provider": source_data["provider"], "path": source_data["repository"],
        "sha": source_data["commit_sha"], "credential": ({
            "binding": sealed_item("integration", run.organization_id, UUID(authorization["connection_id"])),
            "envelope": credential,
        } if credential else None),
    }, identity="EXECUTION_SOURCE_TOKEN")


@app.post("/worker/v1/variables")
def redeem(body: Lease, request: Request, db: DB):
    worker, attempt, run, stage = _current(db, request, body)
    row = db.scalar(select(SecretLease).where(SecretLease.attempt_id == attempt.id))
    if not row:
        return {"variables": {}, "seconds": LEASE_SECONDS}
    if row.audience != worker.id or row.expires_at <= now() or row.redeemed_at:
        raise Problem(409, "secret_lease_closed", "The variable lease has expired or was already redeemed.")
    values = _values(db, row)
    if len(values) != len(row.versions) or any(item["revoked"] or not item["envelope"] for item in values):
        raise Problem(409, "secret_lease_revoked", "A pinned variable was revoked or is unavailable.")
    if row.purpose == "build" and any(item["sensitive"] for item in values):
        raise Problem(403, "build_secret_mount_unavailable", "This stage has no authorized BuildKit secret mount.")
    items = [{"binding": sealed_item("variable", run.organization_id, UUID(item["variable_id"]),
                                    project_id=run.project_id, environment_id=row.environment_id,
                                    value_id=UUID(item["value_id"])), "envelope": item["envelope"]} for item in values]
    response = call("vault", "/v1/execution-values", {"items": items}, identity="EXECUTION_VAULT_TOKEN")
    selected = {item["name"]: value for item, value in zip(values, response["values"], strict=True)}
    if worker.profile == "trusted-fixture" and selected != {"PHASE3_TEST_MARKER": "fixture-marker"}:
        raise Problem(403, "fixture_variable_denied", "The synthetic profile only accepts its fixture marker.")
    row.redeemed_at = now()
    row.expires_at = now() + timedelta(seconds=SECRET_SECONDS)
    emit(db, run, "stage.variables_redeemed", stage=stage.key, count=len(items))
    return {"variables": selected, "seconds": SECRET_SECONDS}


@app.post("/worker/v1/logs")
def append(body: Append, request: Request, db: DB):
    _, attempt, run, stage = _current(db, request, body)
    if body.offset < attempt.next_log:
        return {"offset": attempt.next_log}
    if body.offset != attempt.next_log:
        raise Problem(409, "log_offset", "The worker log cursor is out of sequence.")
    spec = _spec(db, run, stage)
    # Repository output from variable-bearing stages is fail-closed against arbitrary transformations.
    if not spec.variables and spec.adapter != "scan":
        for item in body.lines[:max(0, LOG_LIMIT - attempt.next_log)]:
            message = CONTROL.sub("", item.text)
            sequence = emit(db, run, "stage.log", stage=stage.key, stage_id=str(stage.id),
                            attempt_id=str(attempt.id), level=item.level, text=message)
            db.add(Log(**scope_for(run), stage_id=stage.id, attempt_id=attempt.id, sequence=sequence,
                       level=item.level, text=message))
        if attempt.next_log < LOG_LIMIT <= attempt.next_log + len(body.lines):
            emit(db, run, "stage.log_limit", stage=stage.key, reason="The log storage limit was reached.")
    attempt.next_log += len(body.lines)
    return {"offset": attempt.next_log}


def _artifacts(db: DB, run: Run, stage: StageRun, attempt: Attempt, uploads: list[Upload]) -> None:
    total = 0
    seen = set()
    for item in uploads:
        key = (item.kind, item.filename)
        if key in seen or not SAFE_ARTIFACT.fullmatch(item.filename) or ".." in item.filename:
            raise Problem(422, "invalid_artifact", "The artifact name is invalid or duplicated.")
        seen.add(key)
        try:
            data = base64.b64decode(item.data, validate=True)
        except (binascii.Error, ValueError) as exc:
            raise Problem(422, "invalid_artifact", "The artifact content is invalid.") from exc
        total += len(data)
        if total > MAX_FILE:
            raise Problem(422, "artifact_limit", "The artifacts exceed the storage limit.")
        checksum = hashlib.sha256(data).hexdigest()
        record = Artifact(**scope_for(run), stage_id=stage.id, attempt_id=attempt.id, filename=item.filename,
                          kind=item.kind, sha256=checksum, size=len(data), storage_key=checksum,
                          expires_at=now() + timedelta(days=14), local_bytes=data)
        db.add(record)
        db.flush()
        emit(db, run, "stage.artifact", stage=stage.key, artifact_id=str(record.id), artifact_kind=item.kind)


@app.post("/worker/v1/finish")
def finish(body: Finish, request: Request, db: DB):
    worker, attempt, run, stage = _current(db, request, body, check_source=False)
    spec = _spec(db, run, stage)
    auth = _source_authorization(db, run)
    status = body.outcome
    reason = {
        "timeout": "The stage exceeded its execution timeout.",
        "exit_code": f"The command exited with code {body.exit_code}.",
        "setup": "The execution sandbox could not prepare this stage.",
        "archive": "The pinned snapshot could not be fetched or safely prepared.",
        "artifact": "The configured output could not be safely collected.",
        "tests": "The test runner did not finish successfully.",
        "variables": "A pinned variable was unavailable or revoked.",
        "runner": "The sandbox worker could not complete the stage.",
    }.get(body.failure)
    if not auth.get("allowed") or auth.get("revoked"):
        status, reason = "blocked", "Execution authorization was revoked."
    lease = db.scalar(select(SecretLease).where(SecretLease.attempt_id == attempt.id)) if spec.variables else None
    if lease and status == "succeeded":
        values = _values(db, lease)
        if not lease.redeemed_at or len(values) != len(lease.versions) or any(item["revoked"] for item in values):
            status, reason = "blocked", "The variable lease expired or was revoked."
    if body.scan is not None and (spec.adapter != "scan" or body.scan.scanner != spec.scanner):
        raise Problem(422, "scanner_mismatch", "The report does not match the leased scanner.")
    if spec.adapter == "scan":
        if body.artifacts or body.tests:
            raise Problem(422, "unsafe_scanner_attachment", "Scanner stages use the sanitized report channel.")
        if auth.get("allowed") and not auth.get("revoked"):
            report = record(db, run, stage, attempt, body.scan or ScanOutput(
                scanner=spec.scanner, status="failed", reason="protocol",
            ))
            policy = Policy.model_validate(run.policy)
            required = scanner_required(spec, policy)
            if report.status != "completed":
                status, reason = ("blocked" if required else "skipped"), report.detail
            elif policy.severity_threshold and any(
                amount and SEVERITIES.get(level, 0) >= SEVERITIES[policy.severity_threshold]
                for level, amount in report.counts.items()
            ):
                status, reason = "blocked", "A scanner finding met the configured severity threshold."
            else:
                status, reason = "succeeded", None
            emit(db, run, "stage.scan", stage=stage.key, scanner=spec.scanner, report_id=str(report.id),
                 report_status=report.status, findings=sum(report.counts.values()),
                 critical=report.counts.get("critical", 0))
    if body.tests and spec.adapter == "test" and status != "blocked" and (
        not spec.variables or worker.profile == "trusted-fixture"
    ):
        summary = body.tests.model_dump()
        if spec.variables:
            summary["details"] = []
        db.add(Result(**scope_for(run), stage_id=stage.id, attempt_id=attempt.id, summary=summary))
        emit(db, run, "stage.tests", stage=stage.key, passed=summary["passed"], failed=summary["failed"])
    if spec.adapter == "package" and status == "succeeded":
        if _security_policy_changed(db, run):
            status, reason = "blocked", "Security policy changed. Start an execution with the new policy."
        elif run.source["environment"] == "production" and db.scalar(select(Finding.id).where(
            Finding.organization_id == run.organization_id, Finding.project_id == run.project_id,
            Finding.max_severity >= SEVERITIES["critical"], Finding.triage_state.in_(("open", "in_review")),
        ).limit(1)):
            status, reason = "blocked", "An unresolved critical finding blocked production packaging."
    if spec.adapter == "package" and status == "succeeded":
        inventory = db.execute(select(Artifact.filename, Artifact.sha256, Artifact.size).where(
            Artifact.run_id == run.id, Artifact.kind != "execution_summary", Artifact.expires_at > now(),
        ).order_by(Artifact.created_at).limit(100))
        manifest = [{"name": filename, "sha256": sha, "size": size} for filename, sha, size in inventory]
        data = base64.b64encode(json.dumps({"commit": run.source["commit_sha"], "artifacts": manifest}).encode())
        _artifacts(db, run, stage, attempt, [Upload(filename="execution-summary.json", kind="execution_summary",
                                                   data=data.decode())])
    if body.artifacts and not spec.variables and status != "blocked":
        _artifacts(db, run, stage, attempt, body.artifacts)
    worker.last_seen_at = now()
    _finish(db, run, stage, attempt, status, reason)
    wake()
    return {"status": status}
