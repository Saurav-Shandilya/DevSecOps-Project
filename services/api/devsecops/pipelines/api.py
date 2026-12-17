"""Authenticated project and workspace execution APIs."""

import time
from collections.abc import Iterator
from datetime import timedelta
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Query, Request
from fastapi.encoders import jsonable_encoder
from fastapi.responses import Response, StreamingResponse
from pydantic import Field
from sqlalchemy import func, select

from ..db import database
from ..errors import Problem
from ..models import Project
from ..repositories import onboarding
from ..repositories.connections import prefix
from ..repositories.contracts import Build, Publish
from ..repositories.models import Configuration, Draft, Environment, Repository
from ..repositories.project_scope import ScopedProject, lock_project, require_active
from ..routes.organizations import create_project
from ..scanning.policy import inherited
from ..schemas import ProjectWrite
from ..security import DB, Principal, principal
from ..workspaces import BUILDERS, MANAGERS, Scope, audit, require_role, workspace_scope
from .export import Provider, validate_workflow, workflow
from .fixtures import archive, catalog
from .github_api import enroll, execution_view, queue_action
from .github_models import GitHubExecution
from .github_workflow import Runner
from .github_workflow import lint as lint_github_workflow
from .github_workflow import render as render_github_workflow
from .graph import (
    Contract,
    Graph,
    Policy,
    enforce_graph,
    generate,
    stage_catalog,
    topological,
    validate_graph,
)
from .models import Artifact, Attempt, Event, ExecutionPolicy, Log, Result, Run, StageRun, Version
from .service import (
    assert_concurrency,
    create_run,
    details,
    duplicate,
    latest_policy,
    lookup_run,
    project_deployment_spec,
    project_inputs,
    publish_version,
    run_view,
    validate_variables,
    version_view,
)
from .state import (
    FAILED,
    TERMINAL,
    advance,
    canonical_digest,
    emit,
    now,
    set_run,
    set_stage,
    stages_for,
    wake,
)

router = APIRouter(prefix=prefix + "/projects/{project_id}", tags=["Pipelines"])
workspace = APIRouter(prefix=prefix, tags=["Executions"])
Limit = Annotated[int, Query(ge=1, le=100)]
Cursor = Annotated[int, Query(ge=0, le=2_147_483_647)]


class Preview(Contract):
    services: list[Build] = Field(default_factory=list, max_length=10)


class Save(Preview):
    revision: int = Field(ge=0)
    graph: Graph


class Export(Preview):
    graph: Graph
    provider: Provider
    text: str | None = Field(default=None, max_length=96_000)
    runner: Runner = Runner()
    environment: Literal["development", "preview", "testing", "staging", "production"] = "testing"
    target_id: UUID | None = None
    snyk_enabled: bool = False


class ValidateBody(Preview):
    graph: Graph
    environment: Literal["development", "preview", "testing", "staging", "production"] = "testing"
    runner: Runner = Runner()


class RecommendBody(Preview):
    use_ai: bool = False


class Start(Publish):
    pipeline_version_id: UUID
    request_id: UUID
    execution_provider: Literal["local", "github-actions"] | None = None
    github_workflow_id: UUID | None = None


class RequestKey(Contract):
    request_id: UUID


def effective_policy(db: DB, project) -> tuple[ExecutionPolicy | None, Policy]:
    row = latest_policy(db, project)
    return row, inherited(db, project.organization_id, Policy.model_validate(row.rules) if row else Policy())


@router.post("/pipeline/preview")
def preview(body: Preview, db: DB, project: ScopedProject):
    draft, report, builds, _ = project_inputs(db, project, body.services)
    deployment = project_deployment_spec(db, project)
    return {"graph": generate(builds[0], report.payload, builds, deployment=deployment), "revision": draft.revision,
            "services": report.payload["services"], "primary_root": builds[0]["root"]}


@router.post("/pipeline/versions", status_code=201)
def save(body: Save, db: DB, actor: Principal, scope: Scope, project: ScopedProject):
    return publish_version(db, project, actor, scope, body.graph, body.revision, body.services)


@router.get("/pipeline/versions")
def versions(db: DB, project: ScopedProject, before: Annotated[int | None, Query(gt=0)] = None):
    query = select(Version).where(Version.project_id == project.id)
    if before:
        query = query.where(Version.number < before)
    found = list(db.scalars(query.order_by(Version.number.desc()).limit(21)))
    return {"items": [version_view(item) for item in found[:20]],
            "next_cursor": found[19].number if len(found) > 20 else None}


@router.get("/pipeline/catalog")
def pipeline_catalog(db: DB, project: ScopedProject, snyk_enabled: bool = False):
    from ..deployments.models import Target

    _, detection, approved, _ = project_inputs(db, project)
    has_target = db.scalar(select(Target.id).where(
        Target.organization_id == project.organization_id, Target.project_id == project.id,
    ).limit(1)) is not None
    return {"items": stage_catalog(detection.payload, approved[0], snyk_enabled=snyk_enabled, has_target=has_target)}


@router.post("/pipeline/validate")
def pipeline_validate(body: ValidateBody, db: DB, project: ScopedProject):
    from ..deployments.models import Target
    from ..scanning.catalog import LABELS

    _, policy = effective_policy(db, project)
    _, detection, approved, _ = project_inputs(db, project, body.services)
    deployment = project_deployment_spec(db, project)
    baseline = generate(approved[0], detection.payload, approved, deployment=deployment)
    env_row = onboarding.env_row(db, project, body.environment)
    vars_list = onboarding.variable_rows(db, env_row)
    configured = {var.name: {"required": ver.required, "sensitive": ver.sensitive}
                  for var, ver in vars_list if not ver.deleted and not ver.revoked_at and ver.value_id}
    missing = [var.name for var, ver in vars_list if not ver.deleted and ver.required and (not ver.value_id or ver.revoked_at)]
    has_target = db.scalar(select(Target.id).join(Environment, Environment.id == Target.environment_id).where(
        Target.organization_id == project.organization_id, Target.project_id == project.id,
        Environment.name == body.environment,
    ).limit(1)) is not None
    return validate_graph(
        body.graph, baseline, policy, environment=body.environment,
        missing_required_vars=missing, configured_vars=configured,
        has_target=has_target, runner=body.runner.model_dump(), supported_scanners=set(LABELS),
    )


@router.post("/pipeline/recommend")
async def pipeline_recommend(body: RecommendBody, db: DB, project: ScopedProject):
    from ..agents.models import ModelProvider, ProjectSharing, Settings
    from ..agents.queue import call_gateway

    _, detection, approved, _ = project_inputs(db, project, body.services)
    deployment = project_deployment_spec(db, project)
    graph = generate(approved[0], detection.payload, approved, deployment=deployment)
    recs = [
        {"stage_id": s.id, "title": s.name, "category": "scanner" if s.adapter == "scan" else "stage",
         "reason": s.selection_reason or f"Detected {s.runtime} / {s.service} configuration."}
        for s in graph.stages if s.adapter in {"build", "test", "scan", "deploy"}
    ]
    ai_summary = None
    ai_used = False
    if body.use_ai:
        settings_row = db.get(Settings, project.organization_id)
        routing = (settings_row.routing or {}) if settings_row else {}
        default_id = routing.get("default")
        provider_row = db.get(ModelProvider, UUID(default_id)) if default_id else None
        verified = provider_row and provider_row.profile.get("enabled") and (
            provider_row.health.get("verification", {}).get("model_execution_verified")
        )
        local_provider = provider_row and provider_row.profile.get("provider") in {"ollama", "lm-studio"}
        sharing = db.get(ProjectSharing, project.id)
        if verified and (local_provider or (sharing and sharing.allow_external)):
            try:
                import json as _json
                res = await call_gateway("/v1/generate", {
                    "organization_id": str(project.organization_id),
                    "profile": provider_row.profile,
                    "credential": ({"subject_id": str(provider_row.id), "envelope": provider_row.credential}
                                   if provider_row.credential else None),
                    "schema_version": "1",
                    "instruction": "Summarize why these CI/CD stages and security scanners fit the repository in one concise sentence.",
                    "data": _json.dumps({"languages": detection.payload.get("languages", []),
                                         "services": [s.get("framework") for s in detection.payload.get("services", [])],
                                         "stages": [r["title"] for r in recs[:12]]}),
                    "output_schema": {"type": "object", "required": ["summary"],
                                      "properties": {"summary": {"type": "string", "maxLength": 260}},
                                      "additionalProperties": False},
                }, timeout=20)
                ai_summary = _json.loads(res["content"]).get("summary")
                ai_used = bool(ai_summary)
            except Exception:
                ai_summary = None
    return {"graph": graph, "recommendations": recs, "ai_used": ai_used, "ai_summary": ai_summary}


@router.post("/pipeline/export")
def yaml_export(body: Export, db: DB, project: ScopedProject):
    from ..deployments.models import Target

    _, policy = effective_policy(db, project)
    _, detection, approved, _ = project_inputs(db, project, body.services)
    deployment = project_deployment_spec(db, project)
    enforce_graph(body.graph, generate(approved[0], detection.payload, approved, deployment=deployment), policy)
    repo = onboarding.required_repository(db, project)
    deploy_spec = None
    if body.target_id:
        target = db.scalar(select(Target).where(
            Target.id == body.target_id, Target.project_id == project.id,
            Target.organization_id == project.organization_id,
        ))
        if target:
            deploy_spec = {
                "organization_id": project.organization_id, "project_id": project.id,
                "target_id": target.id, "environment": target.configuration["environment"],
                "provider": target.provider, "services": target.configuration.get("services", []),
                "platform_origin": __import__("os").getenv("PUBLIC_ORIGIN", "https://localhost:8443"),
            }
    if body.provider == "github" and repo.provider == "github" and repo.connection_id:
        env_row = onboarding.env_row(db, project, body.environment)
        var_kinds = {var.name: ("secret" if ver.sensitive else "variable")
                     for var, ver in onboarding.variable_rows(db, env_row)}
        raw, unavailable = render_github_workflow(
            body.graph, policy, repo.branch, body.runner,
            variable_kinds=var_kinds, environment=body.environment,
            dockerfile=(approved[0].get("dockerfile") or "Dockerfile"),
            snyk_enabled=body.snyk_enabled, deployment=deploy_spec or deployment,
        )
        lint_github_workflow(raw)
    else:
        unavailable = {}
        raw = workflow(body.graph, policy, body.provider)
    parsed = validate_workflow(raw, body.provider)
    unsupported: list[str] = []
    if body.text is not None:
        edited = validate_workflow(body.text, body.provider)
        if edited != parsed:
            canon_jobs = set((parsed.get("jobs") or {}).keys()) if body.provider == "github" else set()
            edit_jobs = set((edited.get("jobs") or {}).keys()) if body.provider == "github" else set()
            for extra_job in sorted(edit_jobs - canon_jobs):
                unsupported.append(f"Unsupported custom job '{extra_job}' is not represented in the canonical pipeline graph.")
            if isinstance(edited.get("jobs"), dict):
                for jname, jbody in edited["jobs"].items():
                    if isinstance(jbody, dict) and "strategy" in jbody:
                        unsupported.append(f"Matrix strategy on job '{jname}' must be configured through graph stages.")
            if not unsupported:
                unsupported.append("Manual YAML edits differ from the canonical pipeline model.")
            raise Problem(422, "workflow_differs",
                          "Make executable changes in the visual pipeline builder or resolve unsupported YAML blocks.",
                          issues=[{"field": "yaml", "code": "unsupported_yaml", "message": m} for m in unsupported])
    return {"text": raw, "path": ".github/workflows/devsecops.yml" if body.provider == "github" else ".gitlab-ci.yml",
            "valid": True, "unavailable": unavailable, "unsupported_yaml": unsupported}


@router.get("/pipeline/policy")
def get_policy(db: DB, project: ScopedProject):
    row, policy = effective_policy(db, project)
    return {"number": row.number if row else 0, "policy": policy}


@router.put("/pipeline/policy")
def save_policy(body: Policy, db: DB, actor: Principal, scope: Scope, project: ScopedProject):
    require_role(scope, MANAGERS)
    lock_project(db, project)
    require_active(project)
    current = latest_policy(db, project)
    number = current.number + 1 if current else 1
    db.add(ExecutionPolicy(**onboarding.scoped(project), number=number, rules=body.model_dump(), created_by=actor.id))
    audit(db, scope.id, actor, "pipeline.policy_updated", f"v{number}", project_id=project.id)
    return {"number": number, "policy": inherited(db, project.organization_id, body)}


@router.post("/executions", status_code=201)
def start(body: Start, db: DB, actor: Principal, scope: Scope, project: ScopedProject):
    require_role(scope, MANAGERS if body.environment == "production" else BUILDERS)
    lock_project(db, project)
    db.refresh(project)
    require_active(project)
    digest = canonical_digest(body.model_dump(mode="json", exclude_none=True))
    existing = duplicate(db, project, str(body.request_id), digest)
    if existing:
        return run_view(existing)
    version = db.get(Version, body.pipeline_version_id)
    if version is None or version.project_id != project.id:
        raise Problem(404, "pipeline_version_not_found", "Pipeline version not found.")
    extras = [Build.model_validate(row) for row in version.service_configurations[1:]]
    _, report, approved, basis = project_inputs(db, project, extras, revision=body.revision)
    if version.basis != basis:
        raise Problem(409, "pipeline_version_outdated", "Regenerate the pipeline after changing the source or build configuration.")
    chosen, policy = effective_policy(db, project)
    graph = Graph.model_validate(version.graph)
    deployment = project_deployment_spec(db, project)
    enforce_graph(graph, generate(approved[0], report.payload, approved,
                                  legacy=not any("scanner" in stage for stage in version.graph["stages"]),
                                  deployment=deployment), policy)
    assert_concurrency(db, project, policy)
    validate_variables(db, project, body.environment, graph)
    repository = onboarding.required_repository(db, project)
    managed = (body.execution_provider or repository.execution_provider) == "github-actions"
    if managed and (not body.github_workflow_id or repository.provider != "github" or not repository.connection_id):
        raise Problem(409, "github_workflow_review_required", "Select a synchronized GitHub workflow before execution.")
    if managed and body.environment == "production":
        from ..deployments.models import Target
        has_target = db.scalar(select(Target.id).join(Environment, Environment.id == Target.environment_id).where(
            Target.organization_id == project.organization_id, Target.project_id == project.id,
            Environment.name == "production",
        ).limit(1))
        if not has_target:
            raise Problem(409, "github_deployment_authorization_required",
                          "GitHub production execution needs an enrolled approval boundary.")
    fields = {"pipeline_version_id", "request_id", "execution_provider", "github_workflow_id"}
    output = onboarding.publish(Publish.model_validate(body.model_dump(exclude=fields)), db, actor, scope, project)
    run = create_run(db, project, actor, scope, version, db.get(Configuration, output["id"]), chosen, policy,
                     str(body.request_id), digest, "manual", str(repository.connection_id) if repository.connection_id else None,
                     schedule_local=not managed)
    github = enroll(db, scope, project, repository, run, body.github_workflow_id, policy) if managed else None
    wake()
    return {**run_view(run), "github": execution_view(run, github)}


@router.get("/executions/compare")
def compare_runs(base_id: UUID, target_id: UUID, db: DB, project: ScopedProject):
    from ..scanning.models import ScanReport

    base = lookup_run(db, project, base_id)
    target = lookup_run(db, project, target_id)
    base_stages = {row.key: row for row in stages_for(db, base).values()}
    target_stages = {row.key: row for row in stages_for(db, target).values()}
    stage_keys = list(dict.fromkeys([*base_stages.keys(), *target_stages.keys()]))
    stage_diffs = []
    for k in stage_keys:
        bs, ts = base_stages.get(k), target_stages.get(k)
        b_dur = (bs.completed_at - bs.started_at).total_seconds() if bs and bs.started_at and bs.completed_at else None
        t_dur = (ts.completed_at - ts.started_at).total_seconds() if ts and ts.started_at and ts.completed_at else None
        stage_diffs.append({
            "key": k,
            "base_status": bs.status if bs else None,
            "target_status": ts.status if ts else None,
            "base_seconds": b_dur,
            "target_seconds": t_dur,
            "delta_seconds": (t_dur - b_dur) if b_dur is not None and t_dur is not None else None,
        })
    def _counts(run_row):
        tests = list(db.scalars(select(Result).where(Result.run_id == run_row.id)))
        scans = list(db.scalars(select(ScanReport).where(ScanReport.run_id == run_row.id)))
        return {
            "passed": sum(int(t.summary.get("passed", 0)) for t in tests),
            "failed": sum(int(t.summary.get("failed", 0)) for t in tests),
            "findings": sum(sum(int(v) for v in (s.counts or {}).values() if isinstance(v, int)) for s in scans),
        }
    return {
        "base": {**run_view(base), **_counts(base)},
        "target": {**run_view(target), **_counts(target)},
        "stages": stage_diffs,
    }


@router.get("/executions/{run_id}")
def inspect(run_id: UUID, db: DB, project: ScopedProject):
    run = lookup_run(db, project, run_id)
    return {**details(db, run), "github": execution_view(run, db.get(GitHubExecution, run.id))}


@router.post("/executions/{run_id}/{action}", status_code=200)
def transition(run_id: UUID, action: Literal["cancel", "retry", "rerun", "approve"], body: RequestKey,
               db: DB, actor: Principal, scope: Scope, project: ScopedProject):
    require_role(scope, MANAGERS if action == "approve" else BUILDERS)
    lock_project(db, project)
    db.refresh(project)
    require_active(project)
    run = lookup_run(db, project, run_id, lock=True)
    if run.trigger == "remediation" and action in {"retry", "rerun"}:
        raise Problem(409, "remediation_validation_pinned",
                      "Start a new reviewed remediation attempt to run validation again.")
    if run.source["environment"] == "production":
        require_role(scope, MANAGERS)
    applied = db.scalar(select(Event).where(
        Event.run_id == run.id, Event.kind == "run.action", Event.data["request_id"].astext == str(body.request_id),
    ))
    if applied:
        if applied.data["action"] != action:
            raise Problem(409, "idempotency_conflict", "This request identifier belongs to another action.")
        return run_view(run)
    github = db.get(GitHubExecution, run.id)
    if github is not None:
        _, policy = effective_policy(db, project)
        queue_action(db, run, github, action, body.request_id, policy, actor)
        emit(db, run, "run.action", action=action, request_id=str(body.request_id))
        audit(db, scope.id, actor, f"pipeline.{action}", str(run.id), project_id=project.id)
        return {**run_view(run), "github": execution_view(run, github)}
    if action == "rerun":
        digest = canonical_digest({"action": action, "run": str(run.id)})
        existing = duplicate(db, project, str(body.request_id), digest)
        if existing:
            return run_view(existing)
        chosen, policy = effective_policy(db, project)
        assert_concurrency(db, project, policy)
        version = db.get(Version, run.pipeline_version_id)
        connection = onboarding.required_repository(db, project)
        run = create_run(db, project, actor, scope, version, db.get(Configuration, run.configuration_id),
                         chosen, policy, str(body.request_id), digest, "rerun", run.source.get("connection_id"))
        if connection.full_name != run.source["repository"]:
            raise Problem(409, "repository_changed", "The pinned repository connection changed.")
    elif action == "cancel" and run.status not in TERMINAL:
        for row in stages_for(db, run).values():
            if row.status not in TERMINAL:
                set_stage(db, run, row, "canceled", "Cancelled by a workspace member.")
        set_run(db, run, "canceled", "Cancelled by a workspace member.")
    elif action == "approve" and run.status == "waiting_for_approval":
        run.approved_by = actor.id
        advance(db, run)
    elif action == "retry" and run.status in FAILED:
        chosen, policy = effective_policy(db, project)
        if policy.model_dump() != run.policy:
            raise Problem(409, "execution_policy_changed", "Start a new run using current policy.")
        assert_concurrency(db, project, policy)
        if run.status == "blocked" and all(row.attempt_count == 0 for row in stages_for(db, run).values()):
            raise Problem(409, "execution_not_retryable", "Resolve the configuration block and start a new run.")
        rows = stages_for(db, run)
        graph = Graph.model_validate(db.get(Version, run.pipeline_version_id).graph)
        specs = {item.id: item for item in graph.stages}
        changed = set()
        for key in topological(graph):
            row = rows[key]
            if specs[key].adapter != "unavailable" and (
                row.status in FAILED or changed.intersection(specs[key].dependencies)
            ):
                changed.add(key)
                set_stage(db, run, row, "pending")
        set_run(db, run, "queued")
        db.flush()
        advance(db, run)
    else:
        raise Problem(409, "invalid_execution_transition", "This action is unavailable in the current execution state.")
    if action != "rerun":
        emit(db, run, "run.action", action=action, request_id=str(body.request_id))
    audit(db, scope.id, actor, f"pipeline.{action}", str(run.id), project_id=project.id)
    wake()
    return run_view(run)


def _history(db: DB, scope: Scope, project: UUID | None, before: UUID | None, limit: int):
    query = select(Run, Project.name).join(Project, Project.id == Run.project_id).where(Run.organization_id == scope.id)
    if project:
        query = query.where(Run.project_id == project)
    if before:
        cursor = db.scalar(query.with_only_columns(Run).where(Run.id == before))
        if cursor is None:
            raise Problem(404, "execution_cursor_not_found", "Execution cursor is unavailable.")
        query = query.where((Run.created_at < cursor.created_at) |
                            ((Run.created_at == cursor.created_at) & (Run.id < cursor.id)))
    found = list(db.execute(query.order_by(Run.created_at.desc(), Run.id.desc()).limit(limit + 1)))
    return {"items": [{**run_view(row), "project_name": name} for row, name in found[:limit]],
            "next_cursor": found[limit - 1][0].id if len(found) > limit else None}


@router.get("/executions")
def project_runs(db: DB, scope: Scope, project: ScopedProject, before: UUID | None = None, limit: Limit = 25):
    return _history(db, scope, project.id, before, limit)


@workspace.get("/executions")
def workspace_runs(db: DB, scope: Scope, before: UUID | None = None, limit: Limit = 25):
    return _history(db, scope, None, before, limit)


def _log_view(row: Log):
    return {"sequence": row.sequence, "stage_id": row.stage_id, "attempt_id": row.attempt_id,
            "level": row.level, "text": row.text, "created_at": row.created_at}


@router.get("/executions/{run_id}/logs")
def logs(run_id: UUID, db: DB, project: ScopedProject, after: Cursor = 0,
         limit: Limit = 100, stage: UUID | None = None, level: Literal["info", "error"] | None = None):
    run = lookup_run(db, project, run_id)
    query = select(Log).where(Log.run_id == run.id, Log.sequence > after)
    if stage:
        query = query.where(Log.stage_id == stage)
    if level:
        query = query.where(Log.level == level)
    rows = list(db.scalars(query.order_by(Log.sequence).limit(limit + 1)))
    return {"items": [_log_view(row) for row in rows[:limit]],
            "next_cursor": rows[limit - 1].sequence if len(rows) > limit else None}


@router.get("/executions/{run_id}/logs/download")
def download_logs(run_id: UUID, db: DB, project: ScopedProject):
    run = lookup_run(db, project, run_id)
    rows = db.execute(select(Log.created_at, Log.level, Log.text).where(Log.run_id == run.id)
                      .order_by(Log.sequence).limit(2500)).all()
    output = "".join(f"{timestamp.isoformat()} {level.upper()} {message}\n" for timestamp, level, message in rows)
    return Response(output, media_type="text/plain", headers={"Content-Disposition": 'attachment; filename="execution.log"'})


@router.get("/executions/{run_id}/results")
def results(run_id: UUID, db: DB, project: ScopedProject):
    run = lookup_run(db, project, run_id)
    attempts = db.scalars(select(Attempt).where(Attempt.run_id == run.id).order_by(Attempt.created_at).limit(250))
    reports = db.scalars(select(Result).where(Result.run_id == run.id).order_by(Result.created_at).limit(100))
    artifacts = db.scalars(select(Artifact).where(Artifact.run_id == run.id, Artifact.expires_at > now())
                          .order_by(Artifact.created_at).limit(100))
    return {"attempts": [{"id": row.id, "number": row.number, "stage_id": row.stage_id, "status": row.status,
                          "created_at": row.created_at, "finished_at": row.finished_at, "reason": row.reason}
                         for row in attempts],
            "tests": [{"stage_id": row.stage_id, "attempt_id": row.attempt_id, **row.summary} for row in reports],
            "artifacts": [{"id": row.id, "stage_id": row.stage_id, "attempt_id": row.attempt_id, "kind": row.kind,
                           "filename": row.filename, "size": row.size, "sha256": row.sha256,
                           "expires_at": row.expires_at, "created_at": row.created_at} for row in artifacts]}


@router.get("/executions/{run_id}/artifacts/{artifact_id}")
def artifact(run_id: UUID, artifact_id: UUID, db: DB, project: ScopedProject):
    run = lookup_run(db, project, run_id)
    row = db.scalar(select(Artifact).where(Artifact.id == artifact_id, Artifact.run_id == run.id,
                    Artifact.expires_at > now()))
    if row is None or row.local_bytes is None:
        raise Problem(404, "artifact_not_found", "Artifact not found or expired.")
    return Response(row.local_bytes, media_type="application/octet-stream",
                    headers={"Content-Disposition": f'attachment; filename="{row.filename}"',
                             "Content-Length": str(row.size), "X-Artifact-SHA256": row.sha256})


def _events(db: DB, run_id: UUID, after: int, limit: int) -> list[dict]:
    return [{"sequence": row.sequence, "kind": row.kind, "created_at": row.created_at, "data": row.data}
            for row in db.scalars(select(Event).where(Event.run_id == run_id, Event.sequence > after)
                                  .order_by(Event.sequence).limit(limit))]


@router.get("/executions/{run_id}/events")
def events(run_id: UUID, db: DB, project: ScopedProject, after: Cursor = 0, limit: Limit = 100):
    lookup_run(db, project, run_id)
    rows = _events(db, run_id, after, limit)
    return {"items": rows, "next_cursor": rows[-1]["sequence"] if len(rows) == limit else None}


@router.get("/executions/{run_id}/stream")
def stream(run_id: UUID, request: Request, db: DB, project: ScopedProject, after: Cursor = 0):
    import json

    lookup_run(db, project, run_id)
    preceding = request.headers.get("Last-Event-ID", "")
    if preceding.isascii() and preceding.isdecimal() and len(preceding) < 11:
        after = max(after, int(preceding))

    def produce() -> Iterator[str]:
        nonlocal after
        for _ in range(45):
            try:
                with next_session() as session:
                    user = principal(request, session)
                    workspace_scope(project.organization_id, user, session)
                    lookup_run(session, project, run_id)
                    rows = _events(session, run_id, after, 100)
            except Problem:
                yield "event: access-ended\ndata: {}\n\n"
                return
            for row in rows:
                after = row["sequence"]
                yield f"id: {after}\ndata: {json.dumps(jsonable_encoder(row), ensure_ascii=True)}\n\n"
            if len(rows) < 100:
                if not rows:
                    yield ": keepalive\n\n"
                time.sleep(1.0)

    return StreamingResponse(produce(), media_type="text/event-stream", headers={"X-Accel-Buffering": "no"})


def next_session():
    from contextlib import contextmanager
    return contextmanager(database)()


@workspace.get("/execution-metrics")
def metrics(db: DB, scope: Scope, days: Annotated[int, Query(ge=1, le=90)] = 30):
    window = now() - timedelta(days=days)
    criteria = (Run.organization_id == scope.id, Run.created_at >= window)
    counts = dict(db.execute(select(Run.status, func.count()).where(*criteria).group_by(Run.status)).all())
    succeeded, failed = counts.get("succeeded", 0), counts.get("failed", 0)
    average = db.scalar(select(func.avg(func.extract("epoch", Run.completed_at - Run.started_at)))
                        .where(*criteria, Run.status.in_(TERMINAL)))
    day = func.date_trunc("day", Run.created_at)
    trend = db.execute(select(day, func.count(), func.avg(func.extract("epoch", Run.completed_at - Run.started_at)))
                       .where(*criteria).group_by(day).order_by(day)).all()
    top = db.execute(select(StageRun.key, func.count()).join(Run, Run.id == StageRun.run_id)
                     .where(*criteria, StageRun.status.in_(FAILED)).group_by(StageRun.key)
                     .order_by(func.count().desc(), StageRun.key).limit(8)).all()
    rank = func.row_number().over(partition_by=Run.project_id, order_by=(Run.created_at.desc(), Run.id)).label("rank")
    health = select(Run.project_id, Run.status, rank).where(*criteria).subquery()
    projects = db.execute(select(Project.id, Project.name, health.c.status).join(
        health, health.c.project_id == Project.id).where(health.c.rank == 1).order_by(Project.name).limit(25)).all()
    return {"total": sum(counts.values()), "successful": succeeded, "failed": failed,
            "queued": counts.get("queued", 0), "active": sum(counts.get(key, 0) for key in
                                                           ("preparing", "running", "waiting_for_approval")),
            "success_rate": succeeded / (succeeded + failed + counts.get("timed_out", 0))
            if succeeded + failed + counts.get("timed_out", 0) else None,
            "average_seconds": average, "trend": [{"date": d.date(), "runs": c, "average_seconds": a} for d, c, a in trend],
            "failing_stages": [{"stage": name, "count": count} for name, count in top],
            "health": [{"id": key, "name": name, "status": status} for key, name, status in projects],
            "recent": _history(db, scope, None, None, 8)["items"]}


@workspace.get("/execution-fixtures")
def available_fixtures(scope: Scope):
    return {"items": [{"key": key, "name": row["label"], "sha": row["sha"]} for key, row in catalog().items()]}


@workspace.post("/execution-fixtures/{key}/import", status_code=201)
def import_fixture(key: str, db: DB, scope: Scope, actor: Principal):
    require_role(scope, BUILDERS)
    item = catalog().get(key)
    if item is None:
        raise Problem(404, "fixture_not_found", "This synthetic repository is unavailable.")
    archive(key, item["sha"])
    result = create_project(ProjectWrite(name=item["label"]), db, actor, scope)
    project = db.get(Project, result.id)
    scoped = onboarding.scoped(project)
    full_name = f"examples/{key}"
    db.add(Repository(**scoped, provider="fixture", external_id=key, full_name=full_name,
                      branch="main", commit_sha=item["sha"], root=".",
                      metadata_json={"external_id": key, "full_name": full_name, "provider": "fixture",
                                     "visibility": "fixture", "default_branch": "main", "url": "",
                                     "language": "Multiple" if key == "multi" else None, "updated_at": None,
                                     "description": "Synthetic Phase 3 demonstration repository."}))
    db.add(Draft(**scoped, revision=1, step=2, build={}))
    db.add_all(Environment(**scoped, name=name, revision=0) for name in onboarding.ENVIRONMENTS)
    db.flush()
    audit(db, scope.id, actor, "repository.fixture_imported", full_name, project_id=project.id)
    return onboarding.draft_view(db, project)
