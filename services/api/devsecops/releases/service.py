"""Build a release from persisted pipeline and scanner evidence."""

import hashlib
import tarfile
from collections import defaultdict
from datetime import timedelta
from io import BytesIO

from sqlalchemy import select

from ..pipelines.api import effective_policy
from ..pipelines.graph import Graph, blocking_reason, scanner_required
from ..pipelines.models import Artifact, Attempt, Result, Version
from ..pipelines.state import canonical_digest, now, stages_for
from ..repositories.models import Configuration, Connection, Repository
from ..scanning.catalog import DB_AGE, SEVERITIES
from ..scanning.models import ScanReport

IMAGE_SCANNERS = {"trivy-image", "grype-image"}
MAX_ARTIFACTS = 100
MAX_APPLICATION = 8 * 1024 * 1024


def scope_query(model, project):
    return select(model).where(model.organization_id == project.organization_id, model.project_id == project.id)


def verify_bytes(artifact: Artifact) -> bool:
    content = artifact.local_bytes
    return (content is not None and len(content) == artifact.size
            and hashlib.sha256(content).hexdigest() == artifact.sha256)


def application_digest(artifact: Artifact) -> str | None:
    try:
        with tarfile.open(fileobj=BytesIO(artifact.local_bytes), mode="r:gz") as archive:
            app = next((item for item in archive if item.name == "dist/server"), None)
            if app and app.isfile() and 0 < app.size <= MAX_APPLICATION:
                return "sha256:" + hashlib.sha256(archive.extractfile(app).read(MAX_APPLICATION + 1)).hexdigest()
    except (EOFError, OSError, tarfile.TarError):
        pass
    return None


def release_provenance(db, project, run, application_version):
    timestamp = now()
    version = db.get(Version, run.pipeline_version_id)
    configuration = db.get(Configuration, run.configuration_id)
    _, policy = effective_policy(db, project)
    graph = Graph.model_validate(version.graph)
    stages = stages_for(db, run)
    commit = run.source["commit_sha"]
    repository = db.scalar(scope_query(Repository, project))
    connection = db.get(Connection, repository.connection_id) if repository and repository.connection_id else None
    reasons = []
    if not repository or str(repository.id) != run.source["repository_id"] or (
        run.source.get("connection_id") and (connection is None or connection.revoked_at is not None
        or str(connection.id) != run.source["connection_id"])
    ):
        reasons.append("repository_unavailable")
    if run.status != "succeeded" or not any(
        spec.adapter == "package" and stages[spec.id].status == "succeeded" for spec in graph.stages
    ):
        reasons.append("packaging_incomplete")
    if blocking_reason(graph, policy):
        reasons.append("pipeline_policy_blocked")
    if policy.require_approval and run.approved_by is None:
        reasons.append("pipeline_approval_missing")

    attempts = dict(db.execute(select(Attempt.stage_id, Attempt.id).where(
        Attempt.organization_id == project.organization_id, Attempt.project_id == project.id, Attempt.run_id == run.id,
    ).order_by(Attempt.number)).all())
    tests = {row.attempt_id: row.summary for row in db.scalars(scope_query(Result, project).where(Result.run_id == run.id))}
    test_reports = []
    for spec in graph.stages:
        stage = stages[spec.id]
        if spec.adapter == "build" and stage.status != "succeeded":
            reasons.append("build_incomplete")
        if spec.adapter != "test":
            continue
        attempt_id = attempts.get(stage.id)
        summary = tests.get(attempt_id, {})
        if stage.status != "succeeded" or summary.get("failed") != 0 or not summary.get("passed"):
            reasons.append("test_evidence_missing")
        if summary:
            test_reports.append({"stage": stage.key, "attempt_id": str(attempt_id),
                                 **{key: summary[key] for key in ("passed", "failed", "skipped") if key in summary}})
    if not test_reports:
        reasons.append("test_evidence_missing")

    reports = defaultdict(list)
    sbom_ids = []
    image_subjects = set()
    source_coverage = False
    scan_rows = {row.attempt_id: row for row in db.scalars(scope_query(ScanReport, project).where(
        ScanReport.run_id == run.id,
    ))}
    for spec in graph.stages:
        if spec.adapter != "scan":
            continue
        row = scan_rows.get(attempts.get(stages[spec.id].id))
        fresh = row and (spec.scanner not in DB_AGE or row.database_updated_at is not None
                         and timestamp - timedelta(hours=DB_AGE[spec.scanner]) <= row.database_updated_at)
        qualifies = bool(row and row.status == "completed" and row.scanner == spec.scanner
                         and row.commit_sha == commit and fresh)
        if scanner_required(spec, policy) and not qualifies:
            reasons.append("mandatory_scanner_incomplete")
        if not row:
            continue
        reports[spec.scanner].append({"id": str(row.id), "sha256": row.report_digest, "status": row.status,
                                      "subject_digest": row.subject_digest or None, "qualified": qualifies})
        if row.status == "completed" and any(
            count and SEVERITIES.get(level, 0) >= SEVERITIES[policy.severity_threshold or "critical"]
            for level, count in row.counts.items()
        ):
            reasons.append("security_threshold_exceeded")
        if not qualifies:
            continue
        source_coverage |= spec.phase == 4
        if spec.scanner in IMAGE_SCANNERS and row.subject_digest:
            image_subjects.add(row.subject_digest)
        if spec.scanner == "syft":
            sbom_ids.append(str(row.id))
    if not source_coverage:
        reasons.append("source_scan_missing")
    if not sbom_ids:
        reasons.append("sbom_missing")
    if len(image_subjects) != 1:
        reasons.append("image_scan_missing_or_inconsistent")

    artifacts = list(db.scalars(scope_query(Artifact, project).where(Artifact.run_id == run.id)
                 .order_by(Artifact.created_at, Artifact.id).limit(MAX_ARTIFACTS + 1)))
    if len(artifacts) > MAX_ARTIFACTS:
        reasons.append("artifact_limit")
    inventory = []
    applications = set()
    for item in artifacts[:MAX_ARTIFACTS]:
        if item.attempt_id != attempts.get(item.stage_id):
            continue
        if item.expires_at <= timestamp or not verify_bytes(item):
            reasons.append("artifact_verification_failed")
            continue
        inventory.append({"id": str(item.id), "filename": item.filename, "kind": item.kind,
                          "sha256": item.sha256, "size": item.size})
        if (run.source.get("external_repository_id") == "delivery" and item.kind == "build_output"
                and (digest := application_digest(item))):
            applications.add(digest)
        elif run.source.get("execution_provider") == "github-actions" and item.kind in {"build_output", "image_metadata"}:
            applications.add("sha256:" + item.sha256)
    if not any(item["kind"] == "execution_summary" for item in inventory):
        reasons.append("packaging_inventory_missing")
    if len(applications) != 1 and run.source.get("execution_provider") != "github-actions":
        reasons.append("qualified_application_artifact_missing")
    elif not applications and not image_subjects and run.source.get("execution_provider") == "github-actions":
        reasons.append("qualified_application_artifact_missing")
    return {
        "schema_version": 1, "organization_id": str(project.organization_id), "project_id": str(project.id),
        "application_version": application_version, "repository_id": run.source["repository_id"],
        "repository": run.source["repository"], "commit_sha": commit, "run_id": str(run.id),
        "pipeline_version_id": str(version.id), "pipeline_digest": version.digest,
        "configuration_version_id": str(configuration.id), "configuration_digest": configuration.digest,
        "pipeline_approved_by": str(run.approved_by) if run.approved_by else None,
        "image_archive_digest": next(iter(image_subjects)) if len(image_subjects) == 1 else None,
        "application_digest": next(iter(applications)) if applications else (
            next(iter(image_subjects)) if len(image_subjects) == 1 else None
        ),
        "artifacts": inventory, "test_reports": test_reports, "security_reports": dict(reports), "sbom_ids": sbom_ids,
        "policy": {"digest": canonical_digest(policy.model_dump()), "blockers": sorted(set(reasons))},
    }
