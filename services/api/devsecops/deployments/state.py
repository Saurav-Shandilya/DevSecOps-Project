"""Policy evaluation and state transitions shared with the delivery broker."""

from sqlalchemy import and_

from ..errors import Problem
from ..pipelines.models import Run
from ..pipelines.state import canonical_digest, now
from ..releases.models import Release
from ..releases.service import release_provenance, scope_query
from ..repositories.connections import sealed_item
from ..repositories.internal import call
from ..repositories.models import Configuration, ConfigurationVariable, Environment, Variable, VariableVersion
from .contracts import TargetInput
from .models import TERMINAL, Event, Target


def record(db, row, kind, **data):
    row.sequence += 1
    db.add(Event(organization_id=row.organization_id, project_id=row.project_id, deployment_id=row.id,
                 sequence=row.sequence, kind=kind, data=data))


def transition(db, row, state, reason=None):
    row.state, row.reason = state, reason
    if state in TERMINAL:
        row.completed_at = now()
    record(db, row, "deployment.state", state=state, reason=reason)


def lookup(db, model, project, identity, *, lock=False):
    query = scope_query(model, project).where(model.id == identity)
    row = db.scalar(query.with_for_update() if lock else query)
    if row is None:
        raise Problem(404, "delivery_record_not_found", "The delivery record was not found in this project.")
    return row


def binding(row, release, target, configuration, environment):
    return {
        "schema_version": 1, "organization_id": str(row.organization_id), "project_id": str(row.project_id),
        "deployment_id": str(row.id), "release_id": str(row.release_id), "target_id": str(target.id),
        "target_digest": canonical_digest(target.configuration), "release_digest": release.provenance_digest,
        "commit_sha": release.provenance["commit_sha"],
        "application_digest": release.provenance["application_digest"],
        "image_archive_digest": release.provenance["image_archive_digest"], "environment_id": str(environment.id),
        "environment_revision": environment.revision, "environment": environment.name,
        "configuration_id": str(configuration.id), "configuration_digest": configuration.digest,
        "action": "rollback" if row.rollback_of else "deploy", "rollback_of": str(row.rollback_of) if row.rollback_of else None,
        "expires_at": row.expires_at.isoformat(),
    }


def validate_release(db, project, release):
    if release.state != "ready" or canonical_digest(release.provenance) != release.provenance_digest:
        raise Problem(409, "release_not_ready", "The release did not pass its recorded policy and integrity checks.")
    run = lookup(db, Run, project, release.run_id)
    current = release_provenance(db, project, run, release.application_version)
    if canonical_digest(current) != release.provenance_digest:
        raise Problem(409, "release_evidence_changed", "Release evidence or policy changed after packaging.")
    if run.source["provider"] != "fixture" and run.source.get("execution_provider") != "github-actions":
        raise Problem(409, "release_profile_unavailable", "The private deployment profile requires an enrolled fixture or GitHub Actions release.")
    return run


def validate_target(target, environment, *, github_managed: bool = False):
    settings = TargetInput.model_validate(target.configuration)
    if not github_managed:
        if target.provider not in {"docker", "compose"}:
            raise Problem(409, "provider_unavailable", "This deployment provider has no enrolled execution adapter.")
        if environment.name == "production":
            raise Problem(409, "production_profile_unavailable", "Production requires an independently qualified execution profile.")
    elif environment.name == "production" and not settings.require_approval:
        raise Problem(409, "production_approval_required", "Production targets must require independent human approval.")
    return settings


def runtime_versions(db, project, configuration, settings, environment, *, rollback=False):
    rows = db.execute(scope_query(ConfigurationVariable, project).with_only_columns(Variable, VariableVersion)
         .select_from(ConfigurationVariable).join(VariableVersion, and_(
             VariableVersion.id == ConfigurationVariable.version_id,
             VariableVersion.environment_id == ConfigurationVariable.environment_id,
             VariableVersion.project_id == ConfigurationVariable.project_id,
             VariableVersion.organization_id == ConfigurationVariable.organization_id,
         )).join(Variable, and_(Variable.id == VariableVersion.variable_id,
                               Variable.environment_id == VariableVersion.environment_id,
                               Variable.project_id == VariableVersion.project_id,
                               Variable.organization_id == VariableVersion.organization_id))
         .where(ConfigurationVariable.configuration_id == configuration.id)).all()
    assigned = {name for service in settings.services for name in service.variables}
    runtime = {var.name: (var, version) for var, version in rows if version.availability in {"runtime", "both"}}
    if any(version.required and name not in assigned for name, (_, version) in runtime.items()):
        raise Problem(409, "runtime_assignment_required", "Assign every required runtime variable to a service.")
    if not assigned:
        return {}
    if len(assigned) > 80 or assigned - set(runtime):
        raise Problem(409, "runtime_variables_unavailable", "Some configured runtime variables are missing from the snapshot.")
    used = {name: runtime[name] for name in sorted(assigned)}
    if any(var.environment_id != environment.id or version.revoked_at or version.deleted or
           not version.encrypted_value or not version.value_id or (not rollback and var.current_version != version.number)
           for var, version in used.values()):
        raise Problem(409, "runtime_version_unavailable", "A bound runtime variable is stale, revoked or unavailable.")
    return used


def redeem(db, project, row, configuration, settings, environment):
    versions = runtime_versions(db, project, configuration, settings, environment, rollback=bool(row.rollback_of))
    if not versions:
        return {}
    items = [{"binding": sealed_item("variable", row.organization_id, var.id, project_id=row.project_id,
                                     environment_id=environment.id, value_id=version.value_id),
              "envelope": version.encrypted_value} for var, version in versions.values()]
    response = call("vault", "/v1/execution-values", {"items": items}, identity="EXECUTION_VAULT_TOKEN")
    result = dict(zip(versions, response["values"], strict=True))
    if any(any(character in value for character in ("\n", "\r", "\x00")) for value in result.values()):
        raise Problem(409, "runtime_value_unsupported", "The enrolled Docker profile requires single-line runtime values.")
    return result


def bound_inputs(db, project, row):
    target = lookup(db, Target, project, row.target_id)
    release = lookup(db, Release, project, row.release_id)
    configuration = lookup(db, Configuration, project, row.configuration_id)
    environment = lookup(db, Environment, project, row.environment_id)
    if row.expires_at <= now() or row.binding != binding(row, release, target, configuration, environment) or (
        row.binding_digest != canonical_digest(row.binding)
    ):
        raise Problem(409, "deployment_binding_changed", "The deployment expired or its bound inputs changed.")
    run = validate_release(db, project, release)
    github_managed = run.source.get("execution_provider") == "github-actions"
    settings = validate_target(target, environment, github_managed=github_managed)
    if configuration.environment_id != environment.id or configuration.snapshot["repository_id"] != run.source["repository_id"]:
        raise Problem(409, "deployment_configuration_mismatch", "Select a configuration for this project and environment.")
    runtime_versions(db, project, configuration, settings, environment, rollback=bool(row.rollback_of))
    return target, release, configuration, environment, settings
