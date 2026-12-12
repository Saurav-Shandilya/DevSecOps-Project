"""Scoped read-only tools shared by the orchestrator and MCP transport."""

import io
import json
import re
import tarfile
from collections.abc import Callable
from dataclasses import dataclass
from itertools import islice
from pathlib import PurePosixPath
from uuid import UUID

from pydantic import Field, ValidationError
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from ..deployments.models import Deployment
from ..deployments.models import Event as DeliveryEvent
from ..errors import Problem
from ..models import Project
from ..pipelines import fixtures
from ..pipelines.models import Artifact, Event, Log, Result, Run, StageRun, Version
from ..pipelines.state import now
from ..releases.models import Release
from ..repositories.models import (
    Configuration,
    Detection,
    Draft,
    Environment,
    Repository,
    Variable,
    VariableVersion,
)
from ..scanning.models import Finding, Observation, ScanReport
from .contracts import Agent, Contract, identifier, redact
from .models import Document


class EmptyInput(Contract):
    pass


class SourceInput(Contract):
    path: str = Field(default="", max_length=160)


class SearchInput(Contract):
    query: str = Field(default="", max_length=120)


class EvidenceItem(Contract):
    source: dict
    facts: dict[str, str | int | bool | list[str]]


class ToolResult(Contract):
    evidence: list[EvidenceItem] = Field(max_length=20)
    reason: str | None = None


@dataclass
class Scope:
    db: Session
    project: Project
    run: Run | None
    finding: Finding | None
    embedding: list[float] | None = None
    embedding_space: str = "all-minilm"
    deployment_id: UUID | None = None

    def query(self, table):
        return select(table).where(table.organization_id == self.project.organization_id, table.project_id == self.project.id)


def item(kind: str, key, **facts) -> EvidenceItem:
    return EvidenceItem(source={"kind": kind, "id": str(key)}, facts={
        name: value for name, value in facts.items() if value not in (None, "", [], {})
    })


def names(values, cap=12) -> list[str]:
    return [safe for entry in values[:cap] if (safe := identifier(entry))]


def project_info(scope: Scope, _):
    detection = scope.db.scalar(scope.query(Detection).order_by(Detection.created_at.desc()).limit(1))
    draft = scope.db.get(Draft, scope.project.id)
    configured = draft.build if draft and draft.build else {}
    config = scope.db.get(Configuration, scope.run.configuration_id) if scope.run else None
    if config:
        configured = config.snapshot.get("build", {})
        detection = scope.db.get(Detection, config.detection_id)
    repository = scope.db.scalar(scope.query(Repository))
    missing = scope.db.scalars(select(Variable.name).join(
        VariableVersion, (VariableVersion.variable_id == Variable.id) & (VariableVersion.number == Variable.current_version),
    ).join(Environment, Environment.id == Variable.environment_id).where(
        Variable.organization_id == scope.project.organization_id, Variable.project_id == scope.project.id,
        Environment.name == (scope.run.source["environment"] if scope.run else "testing"),
        VariableVersion.required, ~VariableVersion.deleted,
        VariableVersion.value_id.is_(None) | VariableVersion.revoked_at.is_not(None),
    ).limit(12)).all()
    if detection:
        yield item("detection", detection.id, commit=detection.commit_sha, languages=names(detection.payload.get("languages", [])),
                   manifests=names(detection.payload.get("manifests", [])), framework=identifier(configured.get("framework")),
                   runtime=identifier(configured.get("runtime_version")), build_configured=bool(configured.get("build")),
                   test_configured=bool(configured.get("test")), currently_missing_variables=names(list(missing)))
    elif repository:
        yield item("project", scope.project.id, commit=repository.commit_sha, configured=bool(configured))
    else:
        yield item("project", scope.project.id, configured=False)


def build_results(scope: Scope, _):
    if not scope.run:
        return
    version = scope.db.get(Version, scope.run.pipeline_version_id)
    specs = {entry["id"]: entry for entry in version.graph["stages"]}
    for stage in scope.db.scalars(scope.query(StageRun).where(StageRun.run_id == scope.run.id).limit(20)):
        spec = specs[stage.key]
        if spec["adapter"] in {"build", "test", "checkout"}:
            yield item("stage", stage.id, stage=stage.key, status=stage.status, adapter=spec["adapter"],
                       runtime=identifier(spec.get("runtime")), attempts=stage.attempt_count)


LOG_CLASSIFIERS = (
    (r"controlled fixture build error", "The synthetic build command reported its controlled build error"),
    (r"controlled fixture test error", "The recorded test output included the controlled fixture test error"),
    (r"missing script|command not found|no such file", "A configured command or input was unavailable"),
    (r"assertionerror|assertion failed|not ok", "The test runner emitted an assertion or failure event"),
    (r"syntaxerror|syntax error|compile error|compilation fail", "The runtime reported a syntax or compilation error"),
    (r"modulenotfounderror|cannot find module|could not resolve|dependency conflict", "The runtime reported a dependency resolution error"),
    (r"intentional|deliberate|controlled build", "The build log recorded a controlled fixture failure"),
    (r"error|failed", "The recorded log line reported an error"),
)


def logs(scope: Scope, _):
    if not scope.run:
        return
    base = scope.query(Log).where(Log.run_id == scope.run.id)
    for row in scope.db.scalars(base.order_by(Log.sequence.desc()).limit(35)):
        category = next((label for pattern, label in LOG_CLASSIFIERS if re.search(pattern, row.text, re.I)), None)
        if category or row.level in {"error", "warn"}:
            evidence = item("log", row.sequence, sequence=row.sequence, level=row.level,
                            observation=category or "The execution recorded a diagnostic log entry")
            evidence.source["run_id"] = str(row.run_id)
            yield evidence


def test_results(scope: Scope, _):
    if not scope.run:
        return
    for row in scope.db.scalars(scope.query(Result).where(Result.run_id == scope.run.id).limit(8)):
        result = row.summary
        yield item("test", row.attempt_id, failed=int(result.get("failed", 0)), passed=int(result.get("passed", 0)),
                   skipped=int(result.get("skipped", 0)), test_runner=identifier(result.get("framework")))


def finding_results(scope: Scope, _):
    if not scope.finding and not scope.run:
        return
    query = scope.query(Finding)
    if scope.finding:
        query = query.where(Finding.id == scope.finding.id)
    else:
        query = query.join(Observation, Observation.finding_id == Finding.id).join(
            ScanReport, ScanReport.id == Observation.report_id,
        ).where(ScanReport.run_id == scope.run.id).distinct()
    for finding in scope.db.scalars(query.order_by(Finding.max_severity.desc()).limit(8)):
        fact = finding.evidence
        yield item("finding", finding.id, severity=fact.get("severity"), category=fact.get("category"),
                   rule=identifier(fact.get("rule")), package=identifier(fact.get("package")),
                   installed=identifier(fact.get("installed")), fixed=identifier(fact.get("fixed")),
                   advisories=names(fact.get("advisories", [])), weaknesses=names(fact.get("cwe", [])),
                   file=identifier(fact.get("file")))


def reports(scope: Scope, _):
    query = scope.query(ScanReport)
    if scope.finding:
        query = query.join(Observation, Observation.report_id == ScanReport.id).where(
            Observation.finding_id == scope.finding.id)
    elif scope.run:
        query = query.where(ScanReport.run_id == scope.run.id)
    else:
        return
    for report in scope.db.scalars(query.order_by(ScanReport.created_at.desc()).limit(8)):
        yield item("report", report.id, scanner=report.scanner, status=report.status, version=identifier(report.version),
                   report_digest=report.report_digest, findings=sum(report.counts.values()))


def sbom(scope: Scope, _):
    if scope.run:
        for report in scope.db.scalars(scope.query(ScanReport).where(
            ScanReport.run_id == scope.run.id, ScanReport.scanner == "syft", ScanReport.status == "completed",
        ).limit(2)):
            yield item("report", report.id, component_count=len(report.components),
                       components=names([f"{p['name']}@{p['version']}" for p in report.components]))


def policy(scope: Scope, _):
    run = scope.run
    if run:
        yield item("run", run.id, status=run.status, commit=run.source["commit_sha"], environment=run.source["environment"],
                   required_scanners=names(run.policy.get("required_scanners", [])),
                   threshold=identifier(run.policy.get("severity_threshold")),
                   approval_required=bool(run.policy.get("require_approval")), approval_recorded=bool(run.approved_by))
        for row in scope.db.scalars(scope.query(StageRun).where(
            StageRun.run_id == run.id, StageRun.status.in_(["blocked", "failed", "timed_out"]),
        ).limit(8)):
            yield item("stage", row.id, stage=row.key, status=row.status)


def artifacts(scope: Scope, _):
    if scope.run:
        for row in scope.db.scalars(scope.query(Artifact).where(
            Artifact.run_id == scope.run.id, Artifact.expires_at > now(),
        ).limit(8)):
            yield item("artifact", row.id, artifact_kind=row.kind, size=row.size, sha256=row.sha256)


def compare_runs(scope: Scope, _):
    query = scope.query(Run).where(Run.completed_at.is_not(None))
    if scope.run:
        query = query.where(Run.id != scope.run.id, Run.created_at < scope.run.created_at)
    for row in scope.db.scalars(query.order_by(Run.created_at.desc()).limit(4)):
        yield item("run", row.id, status=row.status, commit=row.source["commit_sha"], environment=row.source["environment"])


def execution_events(scope: Scope, _):
    if scope.run:
        query = scope.query(Event).where(
            Event.run_id == scope.run.id, Event.kind.in_(["stage.status", "run.status", "stage.scan"]),
        ).order_by(Event.sequence.desc()).limit(8)
        for row in scope.db.scalars(query):
            evidence = item("execution_event", row.sequence, sequence=row.sequence, event=row.kind,
                            status=identifier(row.data.get("status")), stage=identifier(row.data.get("stage")))
            evidence.source["run_id"] = str(row.run_id)
            yield evidence


def source_file(scope: Scope, args: SourceInput):
    run = scope.run
    repo = scope.db.scalar(scope.query(Repository))
    if run is None or repo is None or run.source["provider"] not in {"fixture", "github"}:
        return
    path = args.path or (scope.finding.evidence.get("file", "") if scope.finding else "")
    if not path and run.source["provider"] == "fixture":
        path = {"build-failure": "build.js", "test-failure": "app.test.js"}.get(
            run.source["external_repository_id"], "",
        )
    parts = PurePosixPath(path)
    allowed_suffixes = {".py", ".js", ".ts", ".tsx", ".jsx", ".go", ".java", ".json", ".toml", ".yaml", ".yml", ".md"}
    if not path or parts.is_absolute() or ".." in parts.parts or not identifier(path) or any(
        part.startswith(".") or re.search(r"credential|secret|passwd|private", part, re.I) for part in parts.parts
    ) or (parts.suffix not in allowed_suffixes and parts.name != "Dockerfile"):
        return
    sha = run.source["commit_sha"]
    if run.source["provider"] == "github":
        from ..repositories.connections import sealed_item
        from ..repositories.internal import call
        from ..repositories.models import Connection

        if not repo.connection_id:
            return
        conn = scope.db.get(Connection, repo.connection_id)
        if not conn or conn.revoked_at or not conn.credential:
            return
        try:
            res = call("source", "/v1/github-actions", {
                "operation": "source_file", "path": repo.full_name, "repository_id": int(repo.external_id),
                "commit": sha, "file_path": path,
                "credential": {"binding": sealed_item("integration", scope.project.organization_id, conn.id),
                               "envelope": conn.credential},
            })
            raw = res["content"]
        except Problem:
            return
        excerpt = redact(raw[:480])
        evidence = item("file", path, path=path, commit=sha, lines=len(raw.splitlines()), code_excerpt=excerpt)
        evidence.source["run_id"] = str(run.id)
        yield evidence
        return
    data = fixtures.archive(run.source["external_repository_id"], sha)
    with tarfile.open(fileobj=io.BytesIO(data), mode="r:gz") as archive:
        member = next((row for row in archive if row.name.removeprefix("./") == path and row.isfile()), None)
        if member and member.size <= 24000:
            raw = archive.extractfile(member).read().decode("utf-8", errors="replace")
            # Approved demonstrations have fixed digests. Report a bounded entry-point
            # preview only for the two controlled failure files.
            excerpt = redact(raw[:360]) if path in {"build.js", "app.test.js"} and (
                run.source["external_repository_id"] in {"build-failure", "test-failure"}
            ) else ""
            evidence = item("file", path, path=path, commit=sha, lines=len(raw.splitlines()), code_excerpt=excerpt)
            evidence.source["run_id"] = str(run.id)
            # The model receives metadata, never an unrestricted portion of the repository.
            yield evidence


def search_memory(scope: Scope, args: SearchInput, *, documentation_only=False):
    query = redact(args.query).casefold()
    params = {"organization": scope.project.organization_id, "project": scope.project.id, "query": query}
    rank = "ts_rank_cd(to_tsvector('simple', content), plainto_tsquery('simple', :query))"
    extra = "OR (embedding IS NOT NULL AND embedding_model = :space)" if scope.embedding else ""
    semantic = ""
    if scope.embedding:
        params["vector"] = json.dumps(scope.embedding)
        params["space"] = scope.embedding_space
        params["dims"] = len(scope.embedding)
        semantic = (" + CASE WHEN embedding_model = :space AND vector_dims(embedding) = :dims "
                    "THEN 1 - (embedding <=> CAST(:vector AS vector)) ELSE 0 END")
    docs = "AND collection IN ('project_docs', 'scanner_docs', 'tool_docs', 'advisories')" if documentation_only else ""
    rows = scope.db.execute(text(f"""
        SELECT id, collection, origin, content FROM ai_documents
        WHERE organization_id = :organization AND project_id = :project AND expires_at > now()
          AND (:query = '' OR to_tsvector('simple', content) @@ plainto_tsquery('simple', :query) {extra})
          {docs}
        ORDER BY ({rank}{semantic}) DESC, created_at DESC LIMIT 5
    """), params)
    for row in rows:
        yield item("memory", row.id, collection=row.collection, excerpt=row.content[:420],
                   retrieval="hybrid" if scope.embedding else "keyword")


def memory(scope: Scope, args: SearchInput):
    return search_memory(scope, args)


def documentation(scope: Scope, args: SearchInput):
    return search_memory(scope, args, documentation_only=True)


class RemediationInput(Contract):
    proposal_id: UUID


def remediation_status(scope: Scope, args: RemediationInput):
    from ..remediation.models import Approval, Attempt, Patch, Proposal

    query = scope.query(Proposal).where(Proposal.id == args.proposal_id)
    if scope.run:
        query = query.where(Proposal.original_run_id == scope.run.id)
    if scope.finding:
        query = query.where(Proposal.finding_id == scope.finding.id)
    proposal = scope.db.scalar(query)
    if not proposal:
        return
    patch = scope.db.scalar(scope.query(Patch).where(Patch.proposal_id == proposal.id)
                            .order_by(Patch.number.desc()).limit(1))
    if not patch:
        yield item("remediation", proposal.id, status=proposal.state, reason=proposal.reason)
        return
    approval = scope.db.scalar(scope.query(Approval).where(Approval.patch_id == patch.id))
    attempt = scope.db.scalar(scope.query(Attempt).where(Attempt.approval_id == approval.id)) if approval else None
    approval_state = approval.state if approval else None
    if approval and approval_state in {"approved", "pending"} and approval.expires_at <= now():
        approval_state = "expired"
    yield item("remediation", proposal.id, status=proposal.state, risk=patch.risk,
               approval=approval_state, validation_checks=patch.validation["checks"],
               verification=attempt.verification["state"] if attempt and attempt.verification else None)


def release_readiness(scope: Scope, _):
    if not scope.run:
        return
    for row in scope.db.scalars(scope.query(Release).where(Release.run_id == scope.run.id)
                                .order_by(Release.created_at.desc()).limit(4)):
        provenance = row.provenance
        yield item("release", row.id, status=row.state, blockers=provenance["policy"]["blockers"],
                   artifacts=len(provenance["artifacts"]), sbom_reports=len(provenance["sbom_ids"]),
                   test_reports=len(provenance["test_reports"]), scanner_reports=len(provenance["security_reports"]))


def deployment_evidence(scope: Scope, _):
    row = None
    if scope.deployment_id:
        row = scope.db.scalar(scope.query(Deployment).where(Deployment.id == scope.deployment_id))
    elif scope.run:
        row = scope.db.scalar(
            scope.query(Deployment).join(Release, Release.id == Deployment.release_id)
            .where(Release.run_id == scope.run.id).order_by(Deployment.created_at.desc()).limit(1)
        )
    if row is None:
        return
    checks = list(scope.db.scalars(scope.query(DeliveryEvent).where(DeliveryEvent.deployment_id == row.id,
        DeliveryEvent.kind == "deployment.health").order_by(DeliveryEvent.sequence.desc()).limit(24)))
    yield item("deployment", row.id, status=row.state, environment=row.binding["environment"],
               failure_reason=row.reason, healthy_checks=sum(check.data["outcome"] == "passed" for check in checks),
               failed_checks=sum(check.data["outcome"] == "failed" for check in checks),
               failed_services=sorted({check.data["service"] for check in checks if check.data["outcome"] == "failed"}),
               rollback=row.rollback_of is not None)


@dataclass(frozen=True)
class Tool:
    description: str
    input: type[Contract]
    handler: Callable
    timeout: int = 3

    def schema(self, name: str):
        return {"name": name, "description": self.description, "inputSchema": self.input.model_json_schema(),
                "outputSchema": ToolResult.model_json_schema(), "annotations": {"readOnlyHint": True}}


TOOLS = {
    "project_metadata": Tool("Read detected project and build configuration metadata.", EmptyInput, project_info),
    "pinned_repository_file": Tool("Verify a file at the pinned synthetic fixture commit.", SourceInput, source_file),
    "pipeline_logs": Tool("Find categorized diagnostic entries in recorded pipeline logs.", EmptyInput, logs),
    "build_results": Tool("Read stage execution outcomes.", EmptyInput, build_results),
    "test_reports": Tool("Read normalized test counts.", EmptyInput, test_results),
    "security_findings": Tool("Read normalized, scoped defensive findings.", EmptyInput, finding_results),
    "scanner_reports": Tool("Read sanitized scanner report provenance.", EmptyInput, reports),
    "sbom_components": Tool("Read the known components from the run's SBOM.", EmptyInput, sbom),
    "policy_evaluation": Tool("Read pinned execution policy, stage blocks and approval state.", EmptyInput, policy),
    "release_artifacts": Tool("Read unexpired build artifact digests.", EmptyInput, artifacts),
    "release_readiness": Tool("Read the immutable release policy verdict and evidence coverage.", EmptyInput, release_readiness),
    "deployment_evidence": Tool("Read the selected rollout outcome and health evidence summary.", EmptyInput, deployment_evidence),
    "compare_executions": Tool("Retrieve earlier execution outcomes in this project.", EmptyInput, compare_runs),
    "execution_events": Tool("Read scoped pipeline status and scan events.", EmptyInput, execution_events),
    "search_memory": Tool("Find in-scope shared records.", SearchInput, memory),
    "approved_documentation": Tool("Find in-scope reviewed documentation and advisories.", SearchInput, documentation),
    "remediation_status": Tool("Read scoped remediation, approval and verification status.", RemediationInput,
                               remediation_status),
}

AGENT_TOOLS: dict[Agent, tuple[str, ...]] = {
    "planner": ("project_metadata", "policy_evaluation", "search_memory", "approved_documentation"),
    "code": ("pinned_repository_file", "project_metadata", "build_results", "pipeline_logs", "approved_documentation"),
    "build": ("pipeline_logs", "build_results", "project_metadata", "compare_executions", "pinned_repository_file"),
    "test": ("test_reports", "pipeline_logs", "compare_executions", "pinned_repository_file"),
    "security": ("security_findings", "scanner_reports", "sbom_components", "pinned_repository_file", "approved_documentation"),
    "release": ("release_readiness", "policy_evaluation", "release_artifacts", "sbom_components", "scanner_reports"),
    "deployment": ("deployment_evidence", "policy_evaluation", "project_metadata", "release_artifacts", "approved_documentation"),
    "incident-response": ("execution_events", "compare_executions", "search_memory", "pipeline_logs"),
}


def execute(scope: Scope, name: str, arguments: dict, allowed: tuple[str, ...]) -> ToolResult:
    if name not in allowed or name not in TOOLS:
        raise Problem(403, "ai_tool_denied", "This tool is outside the granted permissions.")
    tool = TOOLS[name]
    try:
        validated = tool.input.model_validate(arguments)
    except ValidationError as exc:
        raise Problem(422, "ai_tool_arguments_invalid", "The tool arguments do not match the schema.") from exc
    scope.db.execute(text("SELECT set_config('statement_timeout', :timeout, true)"), {"timeout": str(tool.timeout * 1000)})
    entries = list(islice(tool.handler(scope, validated), 20))
    return ToolResult(evidence=entries, reason=None if entries else "No authorized evidence matched this request.")


def source_exists(scope: Scope, source: dict) -> bool:
    kind, key = source["kind"], source["id"]
    if kind == "project":
        return key == str(scope.project.id)
    if kind in {"log", "execution_event", "file"}:
        run_id = UUID(source["run_id"])
        run = scope.db.scalar(scope.query(Run).where(Run.id == run_id))
        if not run:
            return False
        if kind == "file":
            scoped = Scope(scope.db, scope.project, run, scope.finding)
            return bool(list(source_file(scoped, SourceInput(path=key))))
        table = Log if kind == "log" else Event
        return scope.db.scalar(scope.query(table).where(table.run_id == run_id, table.sequence == int(key))) is not None
    if kind == "test":
        return scope.db.scalar(scope.query(Result).where(Result.attempt_id == UUID(key))) is not None
    if kind == "remediation":
        return bool(list(remediation_status(scope, RemediationInput(proposal_id=UUID(key)))))
    if kind == "deployment":
        return key == str(scope.deployment_id) and bool(list(deployment_evidence(scope, None)))
    table = {"run": Run, "stage": StageRun, "finding": Finding, "report": ScanReport, "artifact": Artifact,
             "memory": Document, "detection": Detection, "release": Release}.get(kind)
    if not table:
        return False
    query = scope.query(table).where(table.id == UUID(key))
    if kind in {"memory", "artifact"}:
        query = query.where(table.expires_at > now())
    return scope.db.scalar(query) is not None
