from datetime import UTC, datetime
from typing import Annotated
from uuid import UUID, uuid4

from fastapi import APIRouter, File, Form, UploadFile
from pydantic import SecretStr
from sqlalchemy import select, update

from ..errors import Problem
from ..security import DB, Principal
from ..workspaces import BUILDERS, MANAGERS, Scope, audit, require_role
from .connections import prefix, seal, sealed_item
from .contracts import EnvironmentName, Revision, VariableName, VariableSave, VariableWrite
from .dotenv import MAX_BYTES, parse_dotenv
from .models import Detection, Environment, SecretAudit, Variable, VariableVersion
from .onboarding import env_row, get_draft, scoped, variable_rows
from .project_scope import ScopedProject, require_active

router = APIRouter(prefix=prefix + "/projects/{project_id}/environments/{environment}", tags=["Environment variables"])


def exposed(name: str) -> bool:
    return name.startswith(("VITE_", "NEXT_PUBLIC_"))


def _metadata(variable: Variable, version: VariableVersion) -> dict:
    return {
        "id": variable.id, "name": variable.name, "version": version.number, "version_id": version.id,
        "sensitive": version.sensitive, "required": version.required, "availability": version.availability,
        "configured": version.value_id is not None and version.revoked_at is None and not version.deleted,
        "deleted": version.deleted, "revoked": version.revoked_at is not None,
        "public_exposure": exposed(variable.name), "updated_at": version.created_at,
    }


def _view(db: DB, project: ScopedProject, row: Environment) -> dict:
    current = [(var, version) for var, version in variable_rows(db, row) if not version.deleted]
    draft = get_draft(db, project)
    report = db.get(Detection, draft.detection_id) if draft and draft.detection_id else None
    hints = report.payload["environment_hints"] if report else []
    application_root = draft.build.get("root", ".") if draft else "."
    if application_root != ".":
        hints = [hint for hint in hints if any(
            item["file"].startswith(application_root + "/") for item in hint["evidence"]
        )]
    missing = [var.name for var, version in current if version.required and
               (version.value_id is None or version.revoked_at is not None)]
    return {"name": row.name, "revision": row.revision, "items": [_metadata(var, version) for var, version in current],
            "hints": hints, "missing_required": missing}


def _change(db: DB, project: ScopedProject, scope: Scope, environment: str, revision: int,
            *, allow_archive: bool = False) -> Environment:
    require_role(scope, MANAGERS if environment == "production" else BUILDERS)
    row = env_row(db, project, environment, lock=True)
    db.refresh(project, ["archived_at"])
    if not allow_archive:
        require_active(project)
    if row.revision != revision:
        raise Problem(409, "environment_changed", "Environment settings changed. Reload and review before editing.")
    return row


def _audit(db: DB, project: ScopedProject, environment: Environment, actor: Principal, name: str, action: str):
    db.add(SecretAudit(**scoped(project), environment_id=environment.id, actor_id=actor.id,
                       variable_name=name, action=action))


def _write(db: DB, project: ScopedProject, environment: Environment, actor: Principal,
           inputs: list[VariableWrite]) -> None:
    existing = {var.name: (var, version) for var, version in variable_rows(db, environment)}
    pending = []
    requests = []
    for body in inputs:
        found = existing.get(body.name)
        var, old = found if found else (None, None)
        if var is None:
            var = Variable(**scoped(project), id=uuid4(), environment_id=environment.id,
                           name=body.name, current_version=0)
            db.add(var)
        value = body.value.get_secret_value() if body.value is not None else None
        if value is not None and ("\x00" in value or len(value.encode()) > 12_288):
            raise Problem(422, "variable_value_invalid", "The submitted value is invalid or too large.")
        keep = old is not None and not old.deleted and old.revoked_at is None and value is None
        configured = (keep and old.value_id is not None) or value is not None
        if configured and exposed(var.name) and (body.sensitive or not body.public_ack):
            raise Problem(422, "public_variable_ack_required",
                          f"{var.name} can be published by frontend builds. Use a non-sensitive value and confirm exposure.")
        number = var.current_version + 1
        version = VariableVersion(**scoped(project), environment_id=environment.id, variable_id=var.id,
                                  number=number, sensitive=body.sensitive, required=body.required,
                                  availability=body.availability, deleted=False, created_by=actor.id,
                                  value_id=old.value_id if keep else None,
                                  encrypted_value=old.encrypted_value if keep else None)
        if value is not None:
            version.value_id = uuid4()
            binding = sealed_item("variable", project.organization_id, var.id, project_id=project.id,
                                  environment_id=environment.id, value_id=version.value_id)
            requests.append({"value": value, "binding": binding})
        pending.append((var, version, value is not None))
    envelopes = iter(seal(requests)) if requests else iter(())
    # Persist declarations first. Version rows have a composite constraint on these IDs.
    db.flush()
    for var, version, needs_value in pending:
        if needs_value:
            version.encrypted_value = next(envelopes)
        var.current_version = version.number
        db.add(version)
        _audit(db, project, environment, actor, var.name, "created" if version.number == 1 else "updated")
    environment.revision += 1
    audit(db, project.organization_id, actor, "environment.variables_updated", environment.name, project_id=project.id)
    db.flush()


@router.get("/variables")
def variables(db: DB, project: ScopedProject, environment: EnvironmentName) -> dict:
    return _view(db, project, env_row(db, project, environment))


@router.put("/variables/{name}")
def save_variable(name: VariableName, body: VariableSave, db: DB, actor: Principal,
                  scope: Scope, project: ScopedProject, environment: EnvironmentName) -> dict:
    if body.name != name:
        raise Problem(422, "variable_name_mismatch", "The variable name must match the selected entry.")
    row = _change(db, project, scope, environment, body.revision)
    _write(db, project, row, actor, [body])
    return _view(db, project, row)


def _get_variable(db: DB, row: Environment, name: str) -> Variable:
    variable = db.scalar(select(Variable).where(
        Variable.environment_id == row.id, Variable.organization_id == row.organization_id, Variable.name == name,
    ))
    if variable is None:
        raise Problem(404, "variable_not_found", "This variable does not exist in the selected environment.")
    return variable


@router.get("/variables/{name}/versions")
def versions(name: VariableName, db: DB, project: ScopedProject, environment: EnvironmentName) -> dict:
    row = env_row(db, project, environment)
    var = _get_variable(db, row, name)
    records = db.scalars(select(VariableVersion).where(VariableVersion.variable_id == var.id)
                         .order_by(VariableVersion.number.desc()).limit(80))
    return {"items": [_metadata(var, version) for version in records]}


@router.post("/variables/{name}/delete")
def remove_variable(name: VariableName, body: Revision, db: DB, actor: Principal, scope: Scope,
                    project: ScopedProject, environment: EnvironmentName) -> dict:
    row = _change(db, project, scope, environment, body.revision, allow_archive=True)
    var = _get_variable(db, row, name)
    previous = db.scalar(select(VariableVersion).where(VariableVersion.variable_id == var.id,
                         VariableVersion.number == var.current_version))
    if previous.deleted:
        raise Problem(404, "variable_not_found", "This variable is already deleted.")
    db.execute(update(VariableVersion).where(VariableVersion.variable_id == var.id,
              VariableVersion.value_id.is_not(None), VariableVersion.revoked_at.is_(None))
              .values(revoked_at=datetime.now(UTC)))
    var.current_version += 1
    db.add(VariableVersion(**scoped(project), environment_id=row.id, variable_id=var.id,
           number=var.current_version, sensitive=previous.sensitive, required=previous.required,
           availability=previous.availability, deleted=True, created_by=actor.id))
    row.revision += 1
    _audit(db, project, row, actor, name, "deleted")
    audit(db, scope.id, actor, "environment.variable_deleted", row.name, project_id=project.id)
    db.flush()
    return _view(db, project, row)


@router.post("/variables/{name}/versions/{version_id}/revoke")
def revoke_version(name: VariableName, version_id: UUID, body: Revision, db: DB, actor: Principal,
                   scope: Scope, project: ScopedProject, environment: EnvironmentName) -> dict:
    row = _change(db, project, scope, environment, body.revision, allow_archive=True)
    var = _get_variable(db, row, name)
    version = db.scalar(select(VariableVersion).where(
        VariableVersion.variable_id == var.id, VariableVersion.id == version_id,
    ))
    if version is None or version.value_id is None:
        raise Problem(404, "variable_version_not_found", "This version has no stored value.")
    if version.revoked_at is None:
        # Metadata-only versions may share the same underlying value. Revoke all aliases.
        db.execute(update(VariableVersion).where(
            VariableVersion.variable_id == var.id, VariableVersion.value_id == version.value_id,
            VariableVersion.revoked_at.is_(None),
        ).values(revoked_at=datetime.now(UTC)))
        row.revision += 1
        _audit(db, project, row, actor, name, "value_revoked")
        audit(db, scope.id, actor, "environment.value_revoked", row.name, project_id=project.id)
    db.flush()
    return _view(db, project, row)


def _read_input(content: str | None, file: UploadFile | None) -> dict[str, str]:
    if (content is None) == (file is None):
        raise Problem(422, "dotenv_source_required", "Paste dotenv content or select one file.")
    raw = file.file.read(MAX_BYTES + 1) if file else content.encode()
    return parse_dotenv(raw)


@router.post("/variable-import/validate")
def import_preview(db: DB, scope: Scope, project: ScopedProject, environment: EnvironmentName,
                   content: Annotated[str | None, Form()] = None,
                   file: Annotated[UploadFile | None, File()] = None) -> dict:
    require_role(scope, MANAGERS if environment == "production" else BUILDERS)
    row = env_row(db, project, environment)
    parsed = _read_input(content, file)
    current = {var.name for var, version in variable_rows(db, row) if not version.deleted}
    return {"items": [{"name": name, "public_exposure": exposed(name), "collision": name in current}
                      for name in parsed], "revision": row.revision}


@router.post("/variable-import/apply")
def apply_import(db: DB, actor: Principal, scope: Scope, project: ScopedProject, environment: EnvironmentName,
                 revision: Annotated[int, Form(ge=0)], replace: Annotated[bool, Form()] = False,
                 public_ack: Annotated[bool, Form()] = False,
                 content: Annotated[str | None, Form()] = None,
                 file: Annotated[UploadFile | None, File()] = None) -> dict:
    row = _change(db, project, scope, environment, revision)
    parsed = _read_input(content, file)
    current = {var.name: version for var, version in variable_rows(db, row) if not version.deleted}
    if not replace and any(name in current for name in parsed):
        raise Problem(409, "dotenv_existing_variables", "Confirm replacement before applying existing variable names.")
    inputs = []
    for name, value in parsed.items():
        previous = current.get(name)
        inputs.append(VariableWrite(name=name, value=SecretStr(value), sensitive=not exposed(name),
                      required=previous.required if previous else False,
                      availability=previous.availability if previous else "runtime", public_ack=public_ack))
    _write(db, project, row, actor, inputs)
    return _view(db, project, row)


@router.get("/secret-audit-log")
def secret_audit(db: DB, scope: Scope, project: ScopedProject, environment: EnvironmentName) -> dict:
    require_role(scope, MANAGERS)
    row = env_row(db, project, environment)
    records = db.scalars(select(SecretAudit).where(SecretAudit.environment_id == row.id)
                         .order_by(SecretAudit.created_at.desc(), SecretAudit.id).limit(100))
    return {"items": [{"name": event.variable_name, "action": event.action, "created_at": event.created_at}
                      for event in records]}
