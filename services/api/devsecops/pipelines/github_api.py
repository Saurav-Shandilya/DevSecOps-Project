"""Workflow review, approval and GitHub run enrollment."""

import difflib
import hashlib
from typing import Literal
from uuid import UUID

from fastapi import APIRouter
from sqlalchemy import select

from ..errors import Problem
from ..repositories import onboarding
from ..repositories.connections import credential, prefix
from ..repositories.contracts import Build, EnvironmentName
from ..repositories.github_actions import blob_sha
from ..repositories.internal import call
from ..repositories.project_scope import ScopedProject, lock_project, require_active
from ..security import DB, Principal
from ..workspaces import MANAGERS, Scope, audit, lock_workspace_role, require_role
from .github_models import GitHubExecution, WorkflowRevision
from .github_workflow import WORKFLOW_PATH, Runner, lint, render
from .graph import Contract, Graph
from .models import Run, Version
from .state import emit, now, scope_for, set_run, set_stage, stages_for

router = APIRouter(prefix=prefix + "/projects/{project_id}/pipeline/github", tags=["GitHub Actions"])


class Prepare(Contract):
    pipeline_version_id: UUID
    runner: Runner = Runner()


class Approve(Contract):
    digest: str
    replace_existing: bool = False


def attached(db, project):
    repo = onboarding.required_repository(db, project)
    if repo.provider != "github" or not repo.connection_id:
        raise Problem(409, "github_app_required", "Connect a GitHub App installation for this repository.")
    return repo


def source(db, scope, repo, operation, **kwargs):
    return call("source", "/v1/github-actions", {"operation": operation, "path": repo.full_name,
                "repository_id": int(repo.external_id), "branch": repo.branch,
                "credential": credential(db, scope, "github", repo.connection_id), **kwargs})


def view(row, *, text=False):
    result = {"id": row.id, "pipeline_version_id": row.pipeline_version_id, "path": WORKFLOW_PATH,
              "branch": row.branch, "base_commit": row.base_commit, "base_blob": row.base_blob,
              "digest": row.digest, "runner": row.runner, "unavailable": row.unavailable,
              "sync": row.sync_result, "created_at": row.created_at}
    if text:
        result["text"] = row.yaml
    return result


def matches(row, repo):
    return (row.repository_id, row.connection_id, row.repository_name, row.external_repository_id, row.branch) == (
        repo.id, repo.connection_id, repo.full_name, repo.external_id, repo.branch,
    )


def scoped_revision(db, project, revision_id):
    row = db.get(WorkflowRevision, revision_id)
    if row is None or row.organization_id != project.organization_id or row.project_id != project.id:
        raise Problem(404, "github_workflow_not_found", "GitHub workflow revision not found.")
    return row


@router.get("/workflows")
def revisions(db: DB, project: ScopedProject):
    rows = db.scalars(select(WorkflowRevision).where(WorkflowRevision.project_id == project.id)
                      .order_by(WorkflowRevision.created_at.desc()).limit(40))
    return {"items": [view(row) for row in rows]}


@router.get("/workflows/{revision_id}")
def revision(revision_id: UUID, db: DB, project: ScopedProject):
    return view(scoped_revision(db, project, revision_id), text=True)


@router.post("/workflows", status_code=201)
def prepare(body: Prepare, db: DB, project: ScopedProject, scope: Scope, actor: Principal):
    from .api import effective_policy
    from .service import project_inputs

    require_role(scope, MANAGERS)
    require_active(project)
    repo = attached(db, project)
    version = db.get(Version, body.pipeline_version_id)
    if version is None or version.project_id != project.id:
        raise Problem(404, "pipeline_version_not_found", "Pipeline version not found.")
    _, _, _, basis = project_inputs(db, project, [Build.model_validate(item) for item in version.service_configurations[1:]])
    if version.basis != basis:
        raise Problem(409, "pipeline_version_outdated", "Save a pipeline version using the current source and build configuration.")
    _, policy = effective_policy(db, project)
    raw, unavailable = render(Graph.model_validate(version.graph), policy, repo.branch, body.runner)
    lint(raw)
    remote = source(db, scope, repo, "inspect")
    row = WorkflowRevision(**onboarding.scoped(project), pipeline_version_id=version.id, repository_id=repo.id,
                           connection_id=repo.connection_id, repository_name=repo.full_name,
                           external_repository_id=repo.external_id, branch=repo.branch, base_commit=remote["commit"],
                           base_blob=remote["blob"], digest=hashlib.sha256(raw.encode()).hexdigest(),
                           blob=blob_sha(raw.encode()), yaml=raw, policy=policy.model_dump(), created_by=actor.id,
                           runner=body.runner.model_dump(), unavailable=unavailable, sync_result={"status": "review"})
    prior = db.scalar(select(WorkflowRevision).where(WorkflowRevision.project_id == project.id,
                      WorkflowRevision.repository_id == repo.id, WorkflowRevision.blob == row.base_blob).limit(1))
    db.add(row)
    db.flush()
    diff = None
    if not row.base_blob or prior:
        diff = "\n".join(difflib.unified_diff(prior.yaml.splitlines() if prior else [], raw.splitlines(),
                                           fromfile=WORKFLOW_PATH, tofile=WORKFLOW_PATH, lineterm=""))
    return {**view(row, text=True), "diff": diff,
            "review_url": f"https://github.com/{repo.full_name}/blob/{row.base_commit}/{WORKFLOW_PATH}"
            if row.base_blob else None}


@router.post("/workflows/{revision_id}/synchronize")
def synchronize(revision_id: UUID, body: Approve, db: DB, project: ScopedProject, scope: Scope, actor: Principal):
    from .api import effective_policy

    require_role(lock_workspace_role(db, scope, actor), MANAGERS)
    lock_project(db, project)
    db.refresh(project, ["archived_at"])
    require_active(project)
    row = scoped_revision(db, project, revision_id)
    repo = attached(db, project)
    _, policy = effective_policy(db, project)
    if not matches(row, repo) or row.policy != policy.model_dump() or row.digest != body.digest:
        raise Problem(409, "github_workflow_review_stale", "Review a fresh workflow revision with the current policy.")
    if row.base_blob and row.base_blob != row.blob and not body.replace_existing:
        raise Problem(409, "github_workflow_replacement_requires_approval", "Approve the exact existing workflow replacement.")
    if row.sync_result["status"] == "review":
        result = source(db, scope, repo, "sync", commit=row.base_commit, blob=row.base_blob,
                        workflow=row.yaml, request_id=str(row.id))
        if result.get("pull_request"):
            result["url"] = f"https://github.com/{repo.full_name}/pull/{result['pull_request']}"
        row.sync_result = result
        audit(db, scope.id, actor, "github.workflow_synchronized", str(row.id), project_id=project.id)
    return view(row)


class PreferredProvider(Contract):
    provider: Literal["local", "github-actions"]


@router.put("/provider")
def preferred(body: PreferredProvider, db: DB, project: ScopedProject, scope: Scope, actor: Principal):
    require_role(lock_workspace_role(db, scope, actor), MANAGERS)
    lock_project(db, project)
    db.refresh(project, ["archived_at"])
    require_active(project)
    repo = attached(db, project)
    repo.execution_provider = body.provider
    audit(db, scope.id, actor, "pipeline.execution_provider_changed", body.provider, project_id=project.id)
    return {"provider": repo.execution_provider}


def enroll(db, scope, project, repo, run, version, policy):
    row = scoped_revision(db, project, version)
    if (not matches(row, repo) or row.pipeline_version_id != run.pipeline_version_id
            or row.policy != policy.model_dump() or row.sync_result["status"] == "review"):
        raise Problem(409, "github_workflow_review_required", "Synchronize a workflow for this pipeline and current policy.")
    inspection = source(db, scope, repo, "inspect")
    if inspection["blob"] != row.blob or inspection["commit"] != run.source["commit_sha"]:
        raise Problem(409, "github_workflow_merge_required", "Merge the workflow and refresh detection at the current branch head.")
    data = GitHubExecution(**scope_for(run), workflow_id=row.id, next_poll_at=now(), jobs={}, evidence={})
    db.add(data)
    for key, stage in stages_for(db, run).items():
        if key in row.unavailable:
            set_stage(db, run, stage, "skipped", row.unavailable[key])
    emit(db, run, "github.dispatch_queued", workflow_id=str(row.id))
    return data


def execution_view(run: Run, row: GitHubExecution | None):
    if row is None:
        return None
    url = f"https://github.com/{run.source['repository']}/actions/runs/{row.provider_run_id}" if row.provider_run_id else None
    return {"run_id": row.provider_run_id, "attempt": row.provider_attempt, "workflow_id": row.workflow_id,
            "url": url, "jobs": row.jobs, "evidence": {key: value for key, value in row.evidence.items() if key != "artifacts"}}


def queue_action(db, run, row, action, request_id, policy, actor):
    from .state import ACTIVE, FAILED

    if action == "approve" or row.action is not None:
        raise Problem(409, "github_action_unavailable", "A GitHub Actions request is already pending or needs review.")
    if action == "cancel" and run.status in ACTIVE and row.dispatch_started_at is None:
        row.next_poll_at = None
        set_run(db, run, "canceled", "Cancelled before submission to GitHub Actions.")
        for stage in stages_for(db, run).values():
            if stage.status == "pending":
                set_stage(db, run, stage, "canceled", run.failure)
        return
    if (not row.provider_run_id or action == "cancel" and run.status not in ACTIVE
            or action == "retry" and run.status not in FAILED or action == "rerun" and run.status in ACTIVE):
        raise Problem(409, "github_action_unavailable", "This action is unavailable for the current GitHub run.")
    if action != "cancel" and (policy.model_dump() != run.policy or (row.provider_attempt or 1) > policy.max_retries):
        raise Problem(409, "github_rerun_policy_blocked", "Current policy or the retry limit requires a fresh execution.")
    row.action = {"operation": action, "id": str(request_id), "attempt": row.provider_attempt, "actor": str(actor.id),
                  "queued_at": now().isoformat()}
    row.next_poll_at = now()


class VariableSync(Contract):
    version_id: UUID
    destination: Literal["environment", "repository"]
    replace_existing: bool = False


@router.get("/variables/{environment}")
def variable_sync_history(environment: EnvironmentName, db: DB, project: ScopedProject):
    from .github_models import GitHubVariableSync

    row = onboarding.env_row(db, project, environment)
    repo = attached(db, project)
    sync = db.scalars(select(GitHubVariableSync).where(
        GitHubVariableSync.environment_id == row.id, GitHubVariableSync.repository_id == repo.id,
        GitHubVariableSync.connection_id == repo.connection_id,
    ).order_by(GitHubVariableSync.created_at.desc()).limit(100))
    return {"items": [{"version_id": item.variable_version_id, "kind": item.kind, "name": item.name,
                       "destination": item.destination, "synchronized_at": item.created_at} for item in sync]}


@router.post("/variables/{environment}")
def synchronize_variable(environment: EnvironmentName, body: VariableSync, db: DB, scope: Scope,
                         project: ScopedProject, actor: Principal):
    from ..repositories.connections import sealed_item
    from .github_models import GitHubVariableSync

    require_role(lock_workspace_role(db, scope, actor), MANAGERS)
    lock_project(db, project)
    db.refresh(project, ["archived_at"])
    require_active(project)
    repo = attached(db, project)
    row = onboarding.env_row(db, project, environment, lock=True)
    if environment == "production":
        raise Problem(409, "github_deployment_authorization_required", "Production values require an enrolled deployment boundary.")
    candidate = next(((var, ver) for var, ver in onboarding.variable_rows(db, row) if ver.id == body.version_id), None)
    if not candidate:
        raise Problem(409, "github_variable_version_stale", "Select the current version of a variable in this environment.")
    var, ver = candidate
    if ver.deleted or ver.revoked_at or not ver.encrypted_value or not ver.value_id:
        raise Problem(409, "github_variable_unavailable", "This variable version does not have an eligible value.")
    kind = "secret" if ver.sensitive else "variable"
    previous = db.scalar(select(GitHubVariableSync).where(
        GitHubVariableSync.environment_id == row.id, GitHubVariableSync.repository_id == repo.id,
        GitHubVariableSync.connection_id == repo.connection_id, GitHubVariableSync.variable_version_id == ver.id,
        GitHubVariableSync.destination == body.destination,
    ))
    if previous:
        return {"status": "synchronized", "version_id": ver.id, "destination": body.destination, "kind": kind}
    binding = sealed_item("variable", project.organization_id, var.id, project_id=project.id,
                          environment_id=row.id, value_id=ver.value_id)
    source(db, scope, repo, "variable", name=var.name.upper(), variable_kind=kind,
           environment=environment if body.destination == "environment" else None,
           variable={"binding": binding, "envelope": ver.encrypted_value}, replace=body.replace_existing)
    db.add(GitHubVariableSync(**onboarding.scoped(project), environment_id=row.id, repository_id=repo.id,
                             connection_id=repo.connection_id, variable_version_id=ver.id, actor_id=actor.id,
                             name=var.name, destination=body.destination, kind=kind))
    audit(db, scope.id, actor, "github.variable_synchronized", str(ver.id), project_id=project.id)
    return {"status": "synchronized", "version_id": ver.id, "destination": body.destination, "kind": kind}
