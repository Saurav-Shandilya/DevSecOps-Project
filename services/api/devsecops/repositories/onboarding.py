import hashlib
import json
from datetime import UTC, datetime
from uuid import UUID

from fastapi import APIRouter
from sqlalchemy import func, select

from ..errors import Problem
from ..models import Membership, Project, User
from ..routes.organizations import create_project
from ..schemas import ProjectWrite, Role
from ..security import DB, Principal
from ..workspaces import BUILDERS, MANAGERS, Scope, activity, audit, require_role
from .connections import prefix, resolve, source
from .contracts import (
    ENVIRONMENTS,
    AccessWrite,
    BuildSave,
    FirstImport,
    LifecycleWrite,
    Publish,
    RepositoryUpdate,
    Revision,
    Selection,
)
from .detection import analyze, valid_root
from .models import (
    Configuration,
    ConfigurationVariable,
    Connection,
    Detection,
    Draft,
    Environment,
    ProjectMember,
    ProjectService,
    Repository,
    Variable,
    VariableVersion,
)
from .project_scope import ScopedProject, lock_project, require_active

org_router = APIRouter(prefix=prefix, tags=["Onboarding"])
router = APIRouter(prefix=prefix + "/projects/{project_id}", tags=["Project configuration"])


def scoped(project: Project) -> dict:
    return {"organization_id": project.organization_id, "project_id": project.id}


def repository(db: DB, project: Project) -> Repository | None:
    return db.scalar(select(Repository).where(Repository.project_id == project.id,
                    Repository.organization_id == project.organization_id))


def required_repository(db: DB, project: Project) -> Repository:
    row = repository(db, project)
    if row is None:
        raise Problem(409, "repository_required", "Import a repository before continuing.")
    return row


def repo_view(db: DB, row: Repository) -> dict:
    connection = db.get(Connection, row.connection_id) if row.connection_id else None
    return {
        **row.metadata_json, "id": row.id, "connection_id": row.connection_id, "branch": row.branch,
        "commit_sha": row.commit_sha, "root": row.root,
        "execution_provider": row.execution_provider,
        "connection_status": ("public" if row.connection_id is None else
                              "revoked" if not connection or connection.revoked_at else "connected"),
    }


def get_draft(db: DB, project: Project, *, expected: int | None = None) -> Draft | None:
    if expected is not None:
        lock_project(db, project)
        db.refresh(project, ["archived_at"])
        require_active(project)
    draft = db.get(Draft, project.id, populate_existing=expected is not None)
    if expected is not None and (draft.revision if draft else 0) != expected:
        raise Problem(409, "draft_revision_conflict", "This draft changed in another session. Reload it and review.")
    return draft


def draft_view(db: DB, project: Project) -> dict:
    draft = get_draft(db, project)
    row = repository(db, project)
    report = db.get(Detection, draft.detection_id) if draft and draft.detection_id else None
    return {
        "project_id": project.id, "project_name": project.name, "revision": draft.revision if draft else 0,
        "step": draft.step if draft else 1, "repository": repo_view(db, row) if row else None,
        "archived_at": project.archived_at,
        "detection": {"id": report.id, "commit_sha": report.commit_sha, **report.payload} if report else None,
        "build": draft.build if draft and draft.build else None,
    }


def _store_repository(db: DB, project: Project, draft: Draft | None, body: Selection, info: dict, branch: dict) -> dict:
    root = valid_root(body.root)
    row = repository(db, project)
    values = {
        "connection_id": body.connection_id, "provider": body.provider, "external_id": info["external_id"],
        "full_name": info["full_name"], "branch": branch["name"], "commit_sha": branch["sha"], "root": root,
        "metadata_json": info,
    }
    changed = row is None or any(getattr(row, key) != values[key] for key in (
        "connection_id", "provider", "external_id", "branch", "commit_sha", "root",
    ))
    if row:
        if row.provider != body.provider or row.external_id != info["external_id"]:
            raise Problem(409, "repository_replacement_requires_project",
                          "Create a new project to bind a different repository. This preserves existing history.")
        if row.provider == "github" and not row.connection_id and body.connection_id:
            row.execution_provider = "github-actions"
        for key, value in values.items():
            setattr(row, key, value)
    else:
        row = Repository(**scoped(project), **values,
                         execution_provider="github-actions" if body.provider == "github" and body.connection_id else "local")
        db.add(row)
    if draft is None:
        db.add(Draft(**scoped(project), revision=1, step=2, build={}))
        db.add_all(Environment(**scoped(project), name=name, revision=0) for name in ENVIRONMENTS)
    elif changed:
        draft.revision += 1
        draft.step = 2
        draft.detection_id = None
        draft.build = {}
    db.flush()
    return draft_view(db, project)


@org_router.post("/onboarding-drafts", status_code=201)
def first_import(body: FirstImport, db: DB, actor: Principal, scope: Scope) -> dict:
    require_role(scope, BUILDERS)
    valid_root(body.root)
    info, branch = resolve(db, scope, body)
    result = create_project(ProjectWrite(name=body.project_name), db, actor, scope)
    project = db.get(Project, result.id)
    state = _store_repository(db, project, None, body, info, branch)
    audit(db, scope.id, actor, "repository.imported", info["full_name"], project_id=project.id)
    return state


@router.get("/onboarding")
def read_draft(db: DB, project: ScopedProject) -> dict:
    return draft_view(db, project)


@org_router.get("/repositories")
def workspace_repositories(db: DB, scope: Scope, before: UUID | None = None) -> dict:
    statement = select(Repository, Project.name).join(Project, Project.id == Repository.project_id).where(
        Repository.organization_id == scope.id,
    )
    if before:
        cursor = db.scalar(select(Repository).where(Repository.id == before, Repository.organization_id == scope.id))
        if cursor is None:
            raise Problem(404, "repository_cursor_unavailable", "The repository cursor is unavailable.")
        statement = statement.where(
            (Repository.created_at < cursor.created_at)
            | ((Repository.created_at == cursor.created_at) & (Repository.id < cursor.id))
        )
    records = list(db.execute(statement.order_by(Repository.created_at.desc(), Repository.id.desc()).limit(31)))
    return {"items": [{**repo_view(db, row), "project_id": row.project_id, "project_name": name}
                      for row, name in records[:30]],
            "next_cursor": records[29][0].id if len(records) > 30 else None}


@router.put("/onboarding/repository")
def attach(body: RepositoryUpdate, db: DB, actor: Principal, scope: Scope, project: ScopedProject) -> dict:
    require_role(scope, BUILDERS)
    require_active(project)
    valid_root(body.root)
    info, branch = resolve(db, scope, body)
    draft = get_draft(db, project, expected=body.revision)
    result = _store_repository(db, project, draft, body, info, branch)
    audit(db, scope.id, actor, "repository.updated", info["full_name"], project_id=project.id)
    return result


@router.get("/repository/commits")
def commits(db: DB, scope: Scope, project: ScopedProject, page: int = 1) -> dict:
    row = required_repository(db, project)
    if not 1 <= page <= 35:
        raise Problem(422, "invalid_page", "Choose a valid page.")
    if row.provider == "fixture":
        return {"items": [{"sha": row.commit_sha, "title": "Phase 3 synthetic example", "author": "DevSecOps examples",
                           "date": "2026-12-10T00:00:00Z", "url": ""}], "next_page": None}
    return source(db, scope, row.provider, row.connection_id, "commits",
                  path=row.full_name, sha=row.commit_sha, page=page)


@router.post("/onboarding/detect")
def detect(body: Revision, db: DB, actor: Principal, scope: Scope, project: ScopedProject) -> dict:
    require_role(scope, BUILDERS)
    require_active(project)
    draft = get_draft(db, project)
    if draft is None or draft.revision != body.revision:
        raise Problem(409, "draft_revision_conflict", "Reload the onboarding draft before running detection.")
    row = required_repository(db, project)
    pinned = (row.full_name, row.commit_sha, row.root, row.connection_id)
    if row.provider == "fixture":
        from ..pipelines.fixtures import archive
        result = analyze(archive(row.external_id, row.commit_sha), row.root)
        if row.external_id == "security":
            result["execution_profile"] = "synthetic-security"
            result["services"].sort(key=lambda service: service["language"] != "Python")
        elif row.external_id.startswith("remediation-"):
            result["execution_profile"] = "synthetic-remediation"
        elif row.external_id == "delivery":
            result["execution_profile"] = "synthetic-delivery"
        else:
            result["execution_profile"] = "synthetic-build-only"
        for item in result["services"]:
            if item["language"] in {"JavaScript", "TypeScript"}:
                item["commands"].update(install="", build="npm run build", test="node --test")
                item["output_directory"] = "dist"
            if item["language"] == "Python":
                item["commands"].update(install="", build="python -m compileall -q .", test="python -m unittest -v")
            if item["language"] == "Go":
                item["commands"].update(install="", build="go build -o dist/example .", test="go test ./...")
                item["output_directory"] = "dist"
    else:
        result = source(db, scope, row.provider, row.connection_id, "detect", path=row.full_name,
                        sha=row.commit_sha, root=row.root)
    draft = get_draft(db, project, expected=body.revision)
    db.refresh(row)
    if pinned != (row.full_name, row.commit_sha, row.root, row.connection_id):
        raise Problem(409, "repository_changed", "The repository selection changed during analysis.")
    report = Detection(**scoped(project), repository_id=row.id, commit_sha=row.commit_sha, root=row.root, payload=result)
    db.add(report)
    db.flush()
    db.add_all(ProjectService(**scoped(project), detection_id=report.id, ordinal=index,
                              root=service["root"], framework=service["framework"])
               for index, service in enumerate(result["services"]))
    draft.detection_id = report.id
    draft.revision += 1
    draft.step = 4 if draft.build else 3
    db.flush()
    audit(db, scope.id, actor, "repository.analyzed", row.full_name, project_id=project.id)
    return draft_view(db, project)


@router.put("/onboarding/build")
def save_build(body: BuildSave, db: DB, actor: Principal, scope: Scope, project: ScopedProject) -> dict:
    require_role(scope, BUILDERS)
    draft = get_draft(db, project, expected=body.revision)
    report = db.get(Detection, draft.detection_id) if draft and draft.detection_id else None
    if report is None:
        raise Problem(409, "detection_required", "Analyze the pinned repository before saving build configuration.")
    configuration = body.configuration
    configuration.root = valid_root(configuration.root)
    allowed = {report.root, *(item["root"] for item in report.payload["services"])}
    if configuration.root not in allowed:
        raise Problem(422, "build_root_requires_detection", "Select a detected service root or update the import root.")
    if configuration.dockerfile:
        configuration.dockerfile = valid_root(configuration.dockerfile)
    if configuration.output_directory:
        configuration.output_directory = valid_root(configuration.output_directory)
    project.name = configuration.project_name
    draft.build = configuration.model_dump()
    draft.step = 4
    draft.revision += 1
    db.flush()
    audit(db, scope.id, actor, "configuration.build_updated", project.name, project_id=project.id)
    return draft_view(db, project)


def env_row(db: DB, project: Project, name: str, *, lock: bool = False) -> Environment:
    statement = select(Environment).where(Environment.project_id == project.id,
                    Environment.organization_id == project.organization_id, Environment.name == name)
    row = db.scalar(statement.with_for_update() if lock else statement)
    if row is None:
        raise Problem(404, "environment_not_found", "Import a repository to configure this project environment.")
    return row


def variable_rows(db: DB, environment: Environment):
    return list(db.execute(select(Variable, VariableVersion).join(
        VariableVersion,
        (VariableVersion.variable_id == Variable.id) & (VariableVersion.number == Variable.current_version),
    ).where(Variable.environment_id == environment.id,
            Variable.organization_id == environment.organization_id).order_by(Variable.name)))


@router.get("/environments")
def environments(db: DB, project: ScopedProject) -> dict:
    records = db.scalars(select(Environment).where(Environment.project_id == project.id,
                         Environment.organization_id == project.organization_id))
    found = {row.name: row for row in records}
    return {"items": [{"id": found[name].id, "name": name, "revision": found[name].revision}
                      for name in ENVIRONMENTS if name in found]}


@router.post("/onboarding/publish", status_code=201)
def publish(body: Publish, db: DB, actor: Principal, scope: Scope, project: ScopedProject) -> dict:
    require_role(scope, MANAGERS if body.environment == "production" else BUILDERS)
    draft = get_draft(db, project, expected=body.revision)
    if draft is None or draft.step < 4 or not draft.build or draft.detection_id is None:
        raise Problem(409, "build_configuration_required", "Save build configuration before publishing.")
    row = required_repository(db, project)
    if repo_view(db, row)["connection_status"] == "revoked":
        raise Problem(409, "integration_revoked", "Reconnect the repository before publishing.")
    environment = env_row(db, project, body.environment, lock=True)
    if environment.revision != body.environment_revision:
        raise Problem(409, "environment_changed", "Environment settings changed. Reload and review before publishing.")
    current = [(variable, version) for variable, version in variable_rows(db, environment) if not version.deleted]
    missing = [variable.name for variable, version in current if version.required and (version.value_id is None or version.revoked_at is not None)]
    if missing:
        raise Problem(422, "required_variable_missing", "Configure required variables before saving: " + ", ".join(missing[:12]))
    if body.skip_variables and any(version.value_id or version.required for _, version in current):
        raise Problem(422, "variables_already_set", "Review and save existing environment variables instead of skipping.")
    if not current and not body.skip_variables:
        raise Problem(422, "skip_confirmation_required", "Confirm that this environment does not need variables.")
    number = db.scalar(select(func.coalesce(func.max(Configuration.number), 0))
                       .where(Configuration.environment_id == environment.id)) + 1
    snapshot = {
        "provider": row.provider, "repository": row.full_name, "repository_id": str(row.id),
        "external_repository_id": row.external_id, "branch": row.branch, "commit_sha": row.commit_sha,
        "import_root": row.root, "detection_id": str(draft.detection_id), "environment": environment.name,
        "build": draft.build, "variables_skipped": body.skip_variables,
        "variable_versions": [{"name": variable.name, "id": str(version.id), "version": version.number}
                              for variable, version in current],
    }
    digest = hashlib.sha256(json.dumps(snapshot, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    record = Configuration(**scoped(project), environment_id=environment.id, detection_id=draft.detection_id,
                           number=number, snapshot=snapshot, digest=digest, created_by=actor.id)
    db.add(record)
    db.flush()
    db.add_all(ConfigurationVariable(**scoped(project), environment_id=environment.id,
               configuration_id=record.id, version_id=version.id) for _, version in current)
    draft.step = 5
    draft.revision += 1
    audit(db, scope.id, actor, "configuration.published", f"{environment.name} v{number}", project_id=project.id)
    return _configuration(record)


def _configuration(record: Configuration) -> dict:
    return {"id": record.id, "number": record.number, "digest": record.digest,
            "created_at": record.created_at, "snapshot": record.snapshot}


@router.get("/configuration-versions")
def history(db: DB, project: ScopedProject, before: UUID | None = None) -> dict:
    statement = select(Configuration).where(Configuration.project_id == project.id,
                         Configuration.organization_id == project.organization_id)
    if before:
        cursor = db.scalar(statement.where(Configuration.id == before))
        if cursor is None:
            raise Problem(404, "configuration_not_found", "The configuration cursor is unavailable.")
        statement = statement.where(
            (Configuration.created_at < cursor.created_at)
            | ((Configuration.created_at == cursor.created_at) & (Configuration.id < cursor.id))
        )
    rows = list(db.scalars(statement.order_by(Configuration.created_at.desc(), Configuration.id.desc()).limit(21)))
    return {"items": [_configuration(row) for row in rows[:20]],
            "next_cursor": rows[19].id if len(rows) > 20 else None}


@router.get("/access")
def read_access(db: DB, scope: Scope, project: ScopedProject) -> dict:
    require_role(scope, MANAGERS)
    members = db.execute(select(Membership.user_id, Membership.role, User.name).join(User, User.id == Membership.user_id)
                         .where(Membership.organization_id == scope.id).order_by(User.name, User.id))
    assigned = set(db.scalars(select(ProjectMember.user_id).where(
        ProjectMember.organization_id == scope.id, ProjectMember.project_id == project.id,
    )))
    return {"restricted": project.restricted, "members": [
        {"user_id": user_id, "name": name, "role": role, "allowed": user_id in assigned}
        for user_id, role, name in members
    ]}


@router.put("/access")
def save_access(body: AccessWrite, db: DB, actor: Principal, scope: Scope, project: ScopedProject) -> dict:
    require_role(scope, MANAGERS)
    lock_project(db, project)
    existing = {item.user_id: item for item in db.scalars(select(ProjectMember).where(
        ProjectMember.organization_id == scope.id, ProjectMember.project_id == project.id,
    ))}
    expected = set(body.user_ids)
    active = set(db.scalars(select(Membership.user_id).where(Membership.organization_id == scope.id,
                    Membership.user_id.in_(expected), Membership.role.not_in((Role.OWNER, Role.ADMIN)))))
    if expected != active:
        raise Problem(422, "invalid_project_member", "Select active non-administrator workspace members.")
    project.restricted = body.restricted
    for user_id in existing.keys() - expected:
        db.delete(existing[user_id])
    db.add_all(ProjectMember(organization_id=scope.id, project_id=project.id, user_id=user_id)
               for user_id in expected - existing.keys())
    db.flush()
    audit(db, scope.id, actor, "project.access_updated", project.name, project_id=project.id)
    return read_access(db, scope, project)


@router.get("/activity")
def project_activity(db: DB, project: ScopedProject) -> dict:
    return {"items": activity(db, project.organization_id, 50, project_id=project.id)}


@router.put("/lifecycle")
def lifecycle(body: LifecycleWrite, db: DB, actor: Principal, scope: Scope, project: ScopedProject) -> dict:
    require_role(scope, MANAGERS)
    lock_project(db, project)
    db.refresh(project, ["archived_at"])
    if body.archived != (project.archived_at is not None):
        project.archived_at = datetime.now(UTC) if body.archived else None
        audit(db, scope.id, actor, "project.archived" if body.archived else "project.restored",
              project.name, project_id=project.id)
    return {"archived_at": project.archived_at}
