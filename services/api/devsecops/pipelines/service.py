"""Project-scoped version publishing and execution requests."""

from uuid import UUID

from sqlalchemy import func, select

from ..errors import Problem
from ..repositories import onboarding
from ..repositories.contracts import Build
from ..repositories.models import Configuration, Detection
from ..scanning.policy import inherited
from ..security import DB, Principal
from ..workspaces import BUILDERS, Scope, audit, require_role
from .graph import Graph, Policy, blocking_reason, enforce_graph, generate, topological
from .models import Dependency, ExecutionPolicy, Pipeline, PipelineStage, Run, StageRun, Version
from .state import ACTIVE, canonical_digest, emit, set_run, set_stage, stages_for


def latest_policy(db: DB, project) -> ExecutionPolicy | None:
    return db.scalar(select(ExecutionPolicy).where(ExecutionPolicy.project_id == project.id)
                     .order_by(ExecutionPolicy.number.desc()).limit(1))


def project_inputs(db: DB, project, builds: list[Build] | None = None, *, revision: int | None = None):
    draft = onboarding.get_draft(db, project, expected=revision)
    detection = db.get(Detection, draft.detection_id) if draft and draft.detection_id else None
    if not detection or not draft.build:
        raise Problem(409, "configuration_required", "Complete repository detection and approve build settings first.")
    approved = [draft.build]
    selectable = {service["root"] for service in detection.payload["services"]}
    for build in builds or []:
        if build.root in {item["root"] for item in approved} or build.root not in selectable:
            raise Problem(422, "invalid_service_root", "Each additional service needs a unique detected root.")
        for path in (build.root, build.output_directory, build.dockerfile):
            if path:
                from ..repositories.detection import valid_root
                valid_root(path)
        approved.append(build.model_dump())
    basis = canonical_digest({"detection_id": str(detection.id), "builds": approved})
    return draft, detection, approved, basis


def version_view(version: Version) -> dict:
    return {"id": version.id, "number": version.number, "digest": version.digest, "basis": version.basis,
            "graph": version.graph, "created_at": version.created_at,
            "service_configurations": version.service_configurations}


def project_deployment_spec(db: DB, project) -> dict | None:
    from ..deployments.models import Target
    from ..repositories.models import Repository

    repo = db.scalar(select(Repository).where(Repository.project_id == project.id,
                                              Repository.organization_id == project.organization_id))
    if not repo or repo.provider != "github" or repo.execution_provider != "github-actions":
        return None
    target = db.scalar(select(Target).where(Target.project_id == project.id,
                                            Target.organization_id == project.organization_id)
                       .order_by(Target.created_at.desc()).limit(1))
    if not target:
        return None
    return {"environment": target.configuration.get("environment", "testing"),
            "require_approval": target.configuration.get("require_approval", True)}


def publish_version(db: DB, project, actor: Principal, scope: Scope, graph: Graph,
                    revision: int, builds: list[Build]) -> dict:
    require_role(scope, BUILDERS)
    _, detection, approved, basis = project_inputs(db, project, builds, revision=revision)
    policy = latest_policy(db, project)
    deployment = project_deployment_spec(db, project)
    enforce_graph(graph, generate(approved[0], detection.payload, approved, deployment=deployment),
                  inherited(db, project.organization_id, Policy.model_validate(policy.rules) if policy else Policy()))
    definition = db.scalar(select(Pipeline).where(Pipeline.project_id == project.id))
    if definition is None:
        definition = Pipeline(**onboarding.scoped(project))
        db.add(definition)
        db.flush()
    payload = graph.model_dump(mode="json")
    digest = canonical_digest({"basis": basis, "graph": payload})
    current = db.scalar(select(Version).where(Version.pipeline_id == definition.id).order_by(Version.number.desc())
                        .limit(1))
    if current and current.digest == digest:
        return version_view(current)
    version = Version(**onboarding.scoped(project), pipeline_id=definition.id, basis=basis, digest=digest,
                      number=(current.number + 1 if current else 1), graph=payload,
                      service_configurations=approved, created_by=actor.id)
    db.add(version)
    db.flush()
    db.add_all(PipelineStage(**onboarding.scoped(project), pipeline_version_id=version.id,
                            key=stage.id, spec=stage.model_dump(mode="json")) for stage in graph.stages)
    db.flush()
    db.add_all(Dependency(**onboarding.scoped(project), pipeline_version_id=version.id, stage_key=stage.id,
                          depends_on=predecessor) for stage in graph.stages for predecessor in stage.dependencies)
    audit(db, scope.id, actor, "pipeline.version_saved", f"v{version.number}", project_id=project.id)
    return version_view(version)


def duplicate(db: DB, project, key: str, digest: str) -> Run | None:
    found = db.scalar(select(Run).where(Run.project_id == project.id, Run.request_key == key))
    if found and found.request_digest != digest:
        raise Problem(409, "idempotency_conflict", "This request identifier already belongs to another operation.")
    return found


def assert_concurrency(db: DB, project, policy: Policy) -> None:
    active = db.scalar(select(func.count()).select_from(Run).where(Run.project_id == project.id, Run.status.in_(ACTIVE)))
    if active >= policy.max_concurrent_runs:
        raise Problem(409, "concurrency_limit", "This project has reached its active execution limit.")


def validate_variables(db: DB, project, environment: str, graph: Graph) -> None:
    row = onboarding.env_row(db, project, environment, lock=True)
    versions = {variable.name: version for variable, version in onboarding.variable_rows(db, row)
                if not version.deleted}
    for stage in graph.stages:
        purpose = "build" if stage.adapter == "build" else "runtime"
        for key in stage.variables:
            version = versions.get(key)
            if not version or not version.value_id or version.revoked_at or version.availability not in {purpose, "both"}:
                raise Problem(422, "stage_variable_unavailable", f"{key} is unavailable to {stage.name} in {environment}.")
            if version.sensitive and purpose == "build":
                raise Problem(422, "build_secret_mount_unavailable",
                              f"{key} requires an isolated BuildKit secret mount, which is unavailable.")
    fixed = {key for stage in graph.stages for key in stage.variables}
    unused = [key for key, version in versions.items() if version.required and version.value_id and key not in fixed]
    if unused:
        raise Problem(422, "required_variables_unassigned",
                      "Assign required variables to an authorized stage: " + ", ".join(unused[:12]))


def create_run(db: DB, project, actor: Principal, scope: Scope, version: Version, configuration: Configuration,
               chosen: ExecutionPolicy | None, policy: Policy, key: str, digest: str, trigger: str,
               connection_id: str | None, *, remediation_source: dict | None = None,
               schedule_local: bool = True) -> Run:
    graph = Graph.model_validate(version.graph)
    stages = {item.id: item for item in graph.stages}
    source = {key: configuration.snapshot[key] for key in (
        "provider", "repository", "branch", "commit_sha", "environment", "repository_id",
        "external_repository_id", "variable_versions",
    )}
    source["connection_id"] = connection_id
    if not schedule_local:
        source["execution_provider"] = "github-actions"
    if remediation_source:
        source.update(remediation_source)
    run = Run(**onboarding.scoped(project), pipeline_version_id=version.id, configuration_id=configuration.id,
              environment_id=configuration.environment_id, policy_id=chosen.id if chosen else None,
              policy=policy.model_dump(), source=source, status="queued", trigger=trigger,
              requested_by=actor.id, request_key=key, request_digest=digest, next_sequence=0)
    db.add(run)
    db.flush()
    rows = {}
    for name in topological(graph):
        item = StageRun(**onboarding.scoped(project), run_id=run.id, key=name, status="pending", attempt_count=0)
        db.add(item)
        rows[name] = item
    db.flush()
    emit(db, run, "run.created", trigger=trigger, commit=source["commit_sha"])
    reason = blocking_reason(graph, policy)
    if reason:
        set_run(db, run, "blocked", reason)
    elif source["provider"] == "fixture" and not fixture_matches(source, graph):
        set_run(db, run, "blocked", "The synthetic demonstration profile only accepts its original snapshot and approved fixture commands.")
    if run.status == "blocked":
        for name, item in rows.items():
            set_stage(db, run, item, "skipped" if stages[name].adapter == "unavailable" else "blocked",
                      stages[name].reason if stages[name].adapter == "unavailable" else run.failure)
    elif schedule_local:
        from .state import advance
        advance(db, run, stage_rows=rows)
    audit(db, scope.id, actor, "pipeline.execution_created", str(run.id), project_id=project.id)
    return run


def fixture_matches(source: dict, graph: Graph) -> bool:
    from .fixtures import catalog

    key = source["external_repository_id"]
    record = catalog().get(key)
    roots = {"multi": {"frontend": "node", "backend": "python"}}
    valid = roots.get(key, {".": next(iter(record["commands"])) if record else ""})
    if key == "security" and record:
        valid = {".": "python"}

    admitted = record and (
        record["sha"] == source["commit_sha"] if not source.get("remediation_approval") else
        record["sha"] == source.get("remediation_base") and source["commit_sha"] in record.get("remediation_commits", {})
    )
    return bool(admitted and all(
        stage.runtime == valid.get(stage.root) and set(stage.commands) <= set(record["commands"][stage.runtime])
        and (not stage.variables or (
            stage.adapter == "test" and stage.runtime == "python" and stage.variables == ["PHASE3_TEST_MARKER"]
        ))
        for stage in graph.stages if stage.adapter in {"build", "test"}
    ))


def lookup_run(db: DB, project, run_id: UUID, *, lock: bool = False) -> Run:
    statement = select(Run).where(Run.id == run_id, Run.project_id == project.id)
    row = db.scalar(statement.with_for_update() if lock else statement)
    if row is None:
        raise Problem(404, "execution_not_found", "Pipeline execution not found.")
    return row


def run_view(run: Run) -> dict:
    return {"id": run.id, "project_id": run.project_id, "pipeline_version_id": run.pipeline_version_id,
            "configuration_id": run.configuration_id, "policy": run.policy,
            "source": {key: value for key, value in run.source.items() if key != "connection_id"},
            "status": run.status, "trigger": run.trigger, "requested_by": run.requested_by,
            "created_at": run.created_at, "started_at": run.started_at, "completed_at": run.completed_at,
            "failure": run.failure, "sequence": run.next_sequence}


def details(db: DB, run: Run) -> dict:
    from .github_models import GitHubExecution, WorkflowRevision

    gh = db.get(GitHubExecution, run.id)
    wf = db.get(WorkflowRevision, gh.workflow_id) if gh else None
    ended = run.status in {"succeeded", "failed", "blocked", "canceled", "skipped", "timed_out"}
    stages = list(stages_for(db, run).values())
    capabilities = {
        "cancel": not ended and run.trigger != "remediation",
        "rerun": ended and run.trigger != "remediation" and (gh is None or gh.provider_run_id is not None),
        "retry_failed": run.status in {"failed", "timed_out", "blocked"} and run.trigger != "remediation"
        and any(s.attempt_count > 0 or gh is not None for s in stages),
        "rerun_stage": False,
        "rerun_stage_reason": "GitHub Actions supports rerunning the full workflow or failed jobs; arbitrary single-stage rerun is unavailable."
        if gh is not None else "Use 'Retry failed stages' to re-run failed downstream work cleanly.",
    }
    return {**run_view(run), "graph": db.get(Version, run.pipeline_version_id).graph,
            "workflow_yaml": wf.yaml if wf else None,
            "capabilities": capabilities,
            "stages": [{"id": str(stage.id), "key": stage.key, "status": stage.status,
                        "attempt_count": stage.attempt_count, "started_at": stage.started_at,
                        "completed_at": stage.completed_at, "failure": stage.failure}
                       for stage in stages]}
