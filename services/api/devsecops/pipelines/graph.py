"""Canonical, provider-neutral Phase 3 execution graph."""

import re
from collections import defaultdict, deque
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

from ..errors import Problem
from ..scanning.catalog import LABELS, Scanner, selections
from .runtimes import runtime_image

Runtime = Literal["node", "python", "maven", "gradle", "go", "static"]
Adapter = Literal["checkout", "build", "test", "package", "scan", "deploy", "unavailable"]
Condition = Literal["on_success", "always"]
Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=90)]
Key = Annotated[str, StringConstraints(pattern=r"^[a-z][a-z0-9_-]{0,62}$")]
PHASES = {
    1: "Initialization", 2: "Build", 3: "Testing", 4: "Source Security",
    5: "Container Security", 6: "Dynamic Security", 7: "Packaging & Release", 8: "Deployment",
}
TOOLS = {
    "node": ["Node.js", "npm"], "python": ["Python", "pip"], "maven": ["Java", "Maven"],
    "gradle": ["Java", "Gradle"], "go": ["Go"], "static": ["HTML", "POSIX shell"],
}
FUTURE = {
    4: "This build-only graph does not include source scanning.",
    5: "Image building and container scanners require a registered image builder.",
    6: "Passive assessment needs an enrolled private preview and authorized traffic evidence.",
    8: "Deployment adapters arrive in Phase 7.",
}


class Contract(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Resource(Contract):
    cpus: float = Field(default=1, ge=.25, le=2)
    memory_mb: int = Field(default=768, ge=128, le=2048)
    processes: int = Field(default=64, ge=16, le=160)
    storage_mb: int = Field(default=256, ge=32, le=512)


class Position(Contract):
    x: float = Field(ge=-50_000, le=50_000)
    y: float = Field(ge=-50_000, le=50_000)


class Stage(Contract):
    id: Key
    name: Name
    phase: int = Field(ge=1, le=8)
    adapter: Adapter
    runtime: Runtime = "static"
    runtime_image: str = Field(default="", max_length=100)
    service: Name = "Workspace"
    root: str = Field(default=".", max_length=250)
    output: str = Field(default="", max_length=250)
    tools: list[Name] = Field(default_factory=list, max_length=8)
    commands: list[Annotated[str, StringConstraints(min_length=1, max_length=500)]] = Field(
        default_factory=list, max_length=6,
    )
    dependencies: list[Key] = Field(default_factory=list, max_length=48)
    variables: list[Annotated[str, StringConstraints(pattern=r"^[A-Za-z_][A-Za-z0-9_]{0,127}$")]] = Field(
        default_factory=list, max_length=80,
    )
    condition: Condition = "on_success"
    resources: Resource = Field(default_factory=Resource)
    timeout_seconds: int = Field(default=300, ge=5, le=3600)
    retries: int = Field(default=0, ge=0, le=3)
    optional: bool = False
    approval: bool = False
    position: Position | None = None
    reason: str | None = Field(default=None, max_length=240)
    scanner: Scanner | None = None
    selection_reason: str | None = Field(default=None, max_length=240)
    report_format: Literal["junit", "go_json", "tap", "unittest"] | None = None
    description: str = Field(default="", max_length=240)
    stage_kind: str = Field(default="", max_length=48)
    runner: dict | None = None
    secret_variables: list[Annotated[str, StringConstraints(pattern=r"^[A-Za-z_][A-Za-z0-9_]{0,127}$")]] = Field(
        default_factory=list, max_length=40,
    )
    continue_on_error: bool = False
    stage_group: str = Field(default="", max_length=60)

    @model_validator(mode="after")
    def boundaries(self):
        expected = {1: {"checkout", "build"}, 2: {"build"}, 3: {"test"}, 4: {"scan", "package"},
                    5: {"scan", "package"}, 6: {"scan"}, 7: {"package", "scan"}, 8: {"deploy", "test"}}.get(self.phase, set())
        if self.adapter not in expected and self.adapter != "unavailable":
            raise ValueError("The adapter is invalid for this phase.")
        for path in (self.root, self.output):
            if path not in {"", "."} and (
                path.startswith("/") or "\\" in path or any(p in {"", ".", ".."} for p in path.split("/"))
                or any(ord(c) < 32 for c in path)
            ):
                raise ValueError("Stage paths must be repository relative.")
        if self.adapter in {"checkout", "scan", "unavailable"} and (self.commands or self.variables or self.secret_variables):
            raise ValueError("This adapter cannot run arbitrary commands or receive application values.")
        if self.adapter in {"build", "test"} and not self.commands and self.stage_kind not in {"approval_gate", "policy_gate"}:
            raise ValueError("Executable build and test stages need a command.")
        if self.adapter == "scan" and (not self.scanner or not self.selection_reason):
            raise ValueError("Scan stages require an approved scanner and selection evidence.")
        if self.adapter == "unavailable" and not self.reason:
            raise ValueError("Unavailable stages need a visible reason.")
        if (len(set(self.dependencies)) != len(self.dependencies)
                or len(set(self.variables)) != len(self.variables)
                or len(set(self.secret_variables)) != len(self.secret_variables)):
            raise ValueError("Duplicate dependencies or variable references are invalid.")
        return self


class Graph(Contract):
    stages: list[Stage] = Field(min_length=8, max_length=48)


class Policy(Contract):
    require_tests: bool = False
    require_source_security: bool = False
    require_container_security: bool = False
    require_approval: bool = False
    stop_on_failure: bool = False
    max_concurrent_runs: int = Field(default=3, ge=1, le=8)
    max_retries: int = Field(default=2, ge=0, le=3)
    required_scanners: list[Scanner] = Field(default_factory=list, max_length=12)
    severity_threshold: Literal["low", "medium", "high", "critical"] | None = None



def topological(graph: Graph) -> list[str]:
    stages = {stage.id: stage for stage in graph.stages}
    if len(stages) != len(graph.stages):
        raise Problem(422, "duplicate_stage", "Each stage must have a unique identifier.")
    if set(PHASES) - {stage.phase for stage in graph.stages}:
        raise Problem(422, "missing_phase", "Keep all eight logical phases in the graph.")
    counts = {stage.id: len(stage.dependencies) for stage in graph.stages}
    successors: dict[str, list[str]] = defaultdict(list)
    for stage in graph.stages:
        for dependency in stage.dependencies:
            if dependency not in stages:
                raise Problem(422, "unknown_dependency", f"Stage {stage.id} refers to an unknown dependency.")
            successors[dependency].append(stage.id)
    pending = deque(name for name in stages if not counts[name])
    ordered = []
    while pending:
        name = pending.popleft()
        ordered.append(name)
        for successor in successors[name]:
            counts[successor] -= 1
            if not counts[successor]:
                pending.append(successor)
    if len(ordered) != len(stages):
        raise Problem(422, "pipeline_cycle", "The pipeline graph contains a cycle.")
    checkout = [stage.id for stage in graph.stages if stage.adapter == "checkout"]
    if len(checkout) != 1 or checkout[0] != "checkout" or stages["checkout"].dependencies:
        raise Problem(422, "checkout_required", "Keep one initialization stage named checkout without dependencies.")
    ancestry: dict[str, set[str]] = {}
    for name in ordered:
        stage = stages[name]
        ancestry[name] = set(stage.dependencies).union(*(ancestry[dep] for dep in stage.dependencies))
        if stage.adapter != "unavailable" and name != "checkout" and "checkout" not in ancestry[name]:
            raise Problem(422, "checkout_dependency_required", f"Stage {name} must depend on initialization.")
        if stage.adapter != "unavailable" and any(stages[dep].adapter == "unavailable" for dep in ancestry[name]):
            raise Problem(422, "unsupported_dependency", f"Executable stage {name} depends on an unavailable phase.")
    return ordered


def enforce_graph(graph: Graph, baseline: Graph, policy: Policy) -> None:
    topological(graph)
    by_id = {stage.id: stage for stage in graph.stages}
    baseline_map = {stage.id: stage for stage in baseline.stages}
    for stage in baseline.stages:
        candidate = by_id.get(stage.id)
        if candidate is None and (not stage.optional or scanner_required(stage, policy)):
            raise Problem(422, "mandatory_stage", f"Keep the planned stage {stage.name}.")
        if candidate is None:
            continue
        if (candidate.adapter, candidate.phase, candidate.runtime, candidate.service, candidate.commands,
                candidate.root, candidate.output, candidate.optional, candidate.report_format, candidate.runtime_image,
                candidate.tools, candidate.reason, candidate.scanner, candidate.selection_reason) != (
            stage.adapter, stage.phase, stage.runtime, stage.service, stage.commands,
            stage.root, stage.output, stage.optional, stage.report_format, stage.runtime_image, stage.tools, stage.reason,
            stage.scanner, stage.selection_reason,
        ):
            raise Problem(422, "unapproved_stage", f"Update approved build settings before changing {stage.name}.")
        if not set(stage.dependencies).issubset(candidate.dependencies):
            raise Problem(422, "mandatory_dependency", f"Preserve the required dependencies for {stage.name}.")
    for stage in graph.stages:
        if stage.retries > policy.max_retries:
            raise Problem(422, "retry_limit", "A stage exceeds the approved retry limit.")
        if stage.id not in baseline_map and not stage.optional:
            raise Problem(422, "unsupported_optional_stage", "Added library stages must remain optional.")


def _runtime(service: dict, build: dict) -> Runtime:
    framework = (build.get("framework") or service.get("framework") or "").lower()
    language = service.get("language", "")
    manager = service.get("manager", "")
    if language == "Java" or framework in {"spring boot", "java"}:
        return "gradle" if manager == "Gradle" else "maven"
    if language == "Python" or framework in {"fastapi", "flask", "django", "python"}:
        return "python"
    if language == "Go" or framework == "go":
        return "go"
    if language == "Static" or framework == "static website":
        return "static"
    if language in {"JavaScript", "TypeScript"} or framework in {"react", "vite", "next.js", "node.js", "express"}:
        return "node"
    return "static"


def _test_command(runtime: Runtime, command: str) -> tuple[str, str]:
    simple = re.fullmatch(r"[a-zA-Z0-9_ ./=-]+", command)
    if runtime == "python" and (command.startswith("pytest ") or command == "pytest"
                                or command.startswith("python -m pytest")):
        if simple and "--junitxml" not in command:
            command += " --junitxml=.devsecops-junit.xml"
        return command, "junit"
    if runtime == "python" and command.startswith("python -m unittest"):
        return command, "unittest"
    if runtime == "go" and simple and (command == "go test" or command.startswith("go test ")):
        if "-json" not in command.split():
            command = command.replace("go test", "go test -json", 1)
        return command, "go_json"
    if runtime == "node" and command in {"node --test", "npm run test", "npm test"}:
        return command, "tap"
    return command, "junit"


def generate(build: dict, evidence: dict, services: list[dict] | None = None, *, legacy: bool = False,
             deployment: dict | None = None) -> Graph:
    selected = services if services is not None else [build]
    result = [Stage(id="checkout", name="Resolve pinned source", phase=1, adapter="checkout",
                    tools=["Provider archive", "Commit verification"], timeout_seconds=120)]
    executable: list[str] = []
    for index, configuration in enumerate(selected, start=1):
        root = configuration.get("root", ".") or "."
        evidence_service = next((item for item in evidence.get("services", []) if item["root"] == root), {})
        runtime = _runtime(evidence_service, configuration)
        service = configuration.get("project_name") or evidence_service.get("name") or f"Service {index}"
        service = service[:90]
        tools = list(TOOLS[runtime])
        runtime_field = "build.runtime_version" if index == 1 else f"services.{index - 2}.runtime_version"
        configured_image = runtime_image(runtime, configuration.get("runtime_version") or "", field=runtime_field)
        manager = evidence_service.get("manager")
        if manager and runtime == "node" and manager != "npm":
            tools = ["Node.js", manager]
        stages = []
        build_commands = [configuration[key] for key in ("install", "build") if configuration.get(key)]
        if not build_commands and runtime == "static" and evidence_service:
            build_commands = ["test -f index.html"]
        name = f"build-{index}"
        result.append(Stage(
            id=name, name="Build", phase=2, adapter="build" if build_commands else "unavailable",
            runtime=runtime, runtime_image=configured_image, service=service, root=root, tools=tools, commands=build_commands,
            dependencies=["checkout"], reason=None if build_commands else "No approved build command.",
            timeout_seconds=configuration.get("timeout_seconds", 600),
        ))
        if build_commands:
            stages.append(name)
        test = configuration.get("test")
        name = f"test-{index}"
        test_cmd, report = _test_command(runtime, test) if test else ("", None)
        installation = [configuration["install"]] if configuration.get("install") else []
        result.append(Stage(id=name, name="Test", phase=3, adapter="test" if test else "unavailable",
                            runtime=runtime, runtime_image=configured_image, service=service, root=root, tools=tools,
                            commands=[*installation, test_cmd] if test else [],
                            dependencies=["checkout"], report_format=report,
                            reason=None if test else "No tests are configured for this service.",
                            timeout_seconds=configuration.get("timeout_seconds", 600)))
        if test:
            stages.append(name)
        executable.extend(stages)
        output = configuration.get("output_directory", "")
        if output and build_commands:
            # Packaging is implemented by the same build attempt so tmpfs output is not shared between sandboxes.
            result[-2].output = output
    if not legacy and evidence.get("execution_profile") != "synthetic-build-only":
        counts: dict[str, int] = defaultdict(int)
        for scanner, phase, target, reason in selections(evidence, build):
            counts[scanner] += 1
            suffix = f"-{counts[scanner]}" if counts[scanner] > 1 else ""
            result.append(Stage(id=f"scan-{scanner}{suffix}", name=LABELS[scanner], phase=phase, adapter="scan",
                                tools=[LABELS[scanner]], scanner=scanner, root=target, selection_reason=reason,
                                optional=True, dependencies=["checkout"],
                                resources=Resource(cpus=1, memory_mb=1024, processes=64, storage_mb=256)))
    for phase in (4, 5, 6):
        if any(stage.phase == phase for stage in result):
            continue
        historical = {4: "Security scanner adapters arrive in Phase 4.",
                      6: "Private preview security checks arrive in Phase 4."}
        reason = historical.get(phase, FUTURE[phase]) if legacy else FUTURE[phase]
        result.append(Stage(id=f"phase-{phase}", name=PHASES[phase],
                            phase=phase, adapter="unavailable", dependencies=["checkout"], reason=reason))
    result.append(Stage(id="release", name="Collect local outputs", phase=7, adapter="package",
                        dependencies=executable or ["checkout"], condition="always", tools=["Artifact inventory"]))
    if deployment:
        result.append(Stage(
            id="deploy", name=f"Deploy ({deployment.get('environment', 'testing')})", phase=8, adapter="deploy",
            dependencies=["release"], approval=bool(deployment.get("require_approval", True)),
            tools=["GitHub OIDC", "Deployment authorization"],
        ))
    else:
        result.append(Stage(id="deploy", name=PHASES[8], phase=8, adapter="unavailable",
                            dependencies=["release"], reason=FUTURE[8]))
    return Graph(stages=result)


def blocking_reason(graph: Graph, policy: Policy) -> str | None:
    scanners = {stage.scanner for stage in graph.stages if stage.adapter == "scan"}
    if policy.require_container_security and not {"trivy-image", "grype-image"}.intersection(scanners):
        return "Policy requires an image vulnerability report from an approved OCI image."
    if set(policy.required_scanners) - scanners:
        return "A scanner required by policy is missing from this pipeline version."
    if (policy.require_source_security or policy.severity_threshold) and not any(
        stage.adapter == "scan" and stage.phase == 4 for stage in graph.stages
    ):
        return "Policy requires source security scan coverage."
    if policy.require_tests and any(stage.phase == 3 and stage.adapter != "test" for stage in graph.stages):
        return "Policy requires an approved test command for every service."
    if not any(stage.adapter in {"build", "test"} for stage in graph.stages):
        return "Configure at least one executable build or test stage."
    return None


def scanner_required(stage: Stage, policy: Policy) -> bool:
    return stage.adapter == "scan" and (
        stage.scanner in policy.required_scanners or policy.require_source_security and stage.phase == 4
        or policy.severity_threshold is not None and stage.phase in {4, 5}
        or policy.require_container_security and stage.scanner in {"trivy-image", "grype-image"}
    )


_SECRET_PATTERN = re.compile(r"(gh[pousr]_[A-Za-z0-9]{20,}|AKIA[0-9A-Z]{16}|sk-[A-Za-z0-9]{20,}|-----BEGIN [A-Z ]+PRIVATE KEY-----)")


def validate_graph(
    graph: Graph,
    baseline: Graph,
    policy: Policy,
    *,
    environment: str = "testing",
    missing_required_vars: list[str] | tuple[str, ...] = (),
    configured_vars: dict[str, dict] | None = None,
    has_target: bool = False,
    runner: dict | None = None,
    supported_scanners: set[str] | None = None,
) -> dict:
    """Return node-scoped validation errors and warnings across structure, policy, variables, runner, and deployment."""
    blocking: list[dict] = []
    warnings: list[dict] = []
    by_id = {stage.id: stage for stage in graph.stages}

    def err(stage_id: str | None, code: str, field: str, message: str):
        blocking.append({"stage_id": stage_id, "code": code, "field": field, "message": message})

    def warn(stage_id: str | None, code: str, field: str, message: str):
        warnings.append({"stage_id": stage_id, "code": code, "field": field, "message": message})

    if runner and runner.get("kind") == "self-hosted" and not (runner.get("group") or "").strip():
        err(None, "invalid_github_runner", "runner.group", "Self-hosted GitHub runner requires a dedicated runner group.")

    try:
        topological(graph)
    except Problem as exc:
        target_id = None
        for stage in graph.stages:
            if stage.id in exc.title or any(dep not in by_id for dep in stage.dependencies):
                target_id = stage.id
                break
        err(target_id, exc.code, "dependencies", exc.title)

    try:
        enforce_graph(graph, baseline, policy)
    except Problem as exc:
        target_id = next((s.id for s in graph.stages if s.name in exc.title or s.id in exc.title), None)
        err(target_id, exc.code, "policy", exc.title)

    if reason := blocking_reason(graph, policy):
        err(None, "policy_blocked", "policy", reason)

    known_vars = configured_vars or {}
    if missing_required_vars:
        err(None, "required_variable_missing", "variables",
            f"Configure required variables for {environment}: {', '.join(missing_required_vars[:8])}.")

    supported = supported_scanners or set(LABELS)
    artifact_producers = {s.id for s in graph.stages if s.adapter in {"build", "scan"} or (s.output and s.adapter == "package")}

    for stage in graph.stages:
        if stage.runner and stage.runner.get("kind") == "self-hosted" and not (stage.runner.get("group") or "").strip():
            err(stage.id, "invalid_github_runner", "runner", f"{stage.name} needs a self-hosted runner group.")
        if stage.adapter == "scan" and stage.scanner and stage.scanner not in supported:
            err(stage.id, "unsupported_scanner", "scanner", f"Scanner {stage.scanner} is not supported for this project.")
        for dep in stage.dependencies:
            upstream = by_id.get(dep)
            if upstream is None:
                err(stage.id, "unknown_dependency", "dependencies", f"{stage.name} depends on missing stage '{dep}'.")
            elif dep == stage.id:
                err(stage.id, "invalid_connection", "dependencies", f"{stage.name} cannot depend on itself.")
            elif upstream.adapter == "unavailable" and stage.adapter != "unavailable":
                err(stage.id, "unsupported_dependency", "dependencies",
                    f"{stage.name} connects to unavailable stage '{upstream.name}'.")
        if any("${{" in cmd or _SECRET_PATTERN.search(cmd) for cmd in stage.commands):
            err(stage.id, "invalid_command", "commands",
                f"{stage.name} contains disallowed workflow expression syntax or plaintext credentials.")
        for var_name in (*stage.variables, *stage.secret_variables):
            if known_vars and var_name not in known_vars:
                warn(stage.id, "missing_environment_variable", "variables",
                     f"{stage.name} references '{var_name}', which is not configured in {environment}.")
        if stage.adapter == "deploy":
            if environment == "production" and not has_target:
                err(stage.id, "deployment_target_required", "deployment",
                    "Production deployment stage requires an enrolled deployment target.")
            if not any(d in artifact_producers or by_id.get(d, stage).adapter == "package" for d in stage.dependencies):
                err(stage.id, "invalid_artifact_dependency", "dependencies",
                    f"{stage.name} must depend on packaging or an artifact-producing stage.")

    return {
        "valid": len(blocking) == 0,
        "blocking_errors": blocking,
        "warnings": warnings,
        "summary": "All deterministic checks passed." if not blocking else f"{len(blocking)} blocking validation issue(s) found.",
    }


def stage_catalog(detection: dict, build: dict, *, snyk_enabled: bool = False, has_target: bool = False) -> list[dict]:
    """Return all 24 configurable pipeline components with compatibility metadata for the Stage Library."""
    services = detection.get("services") or []
    langs = {str(x).lower() for x in detection.get("languages", [])} | {str(s.get("language", "")).lower() for s in services}
    has_dockerfile = bool(build.get("dockerfile") or detection.get("dockerfiles"))
    base_runtime = _runtime(services[0] if services else {}, build)
    base_image = runtime_image(base_runtime, build.get("runtime_version") or "")
    root = build.get("root") or "."

    def entry(
        item_id: str, name: str, category: str, phase: int, adapter: Adapter, stage_kind: str,
        *, available: bool = True, reason: str = "", scanner: Scanner | None = None,
        commands: list[str] | None = None, deps: list[str] | None = None,
        tools: list[str] | None = None, approval: bool = False, description: str = "",
    ) -> dict:
        stage_payload = {
            "id": item_id, "name": name, "phase": phase, "adapter": adapter, "stage_kind": stage_kind,
            "runtime": base_runtime if adapter in {"build", "test"} else "static",
            "runtime_image": base_image if adapter in {"build", "test"} else "",
            "service": build.get("project_name") or "Workspace", "root": root if adapter in {"build", "test", "scan"} else ".",
            "output": "", "tools": tools or [name], "commands": commands or [],
            "dependencies": deps or ["checkout"], "variables": [], "secret_variables": [],
            "condition": "on_success", "timeout_seconds": 300, "retries": 0, "optional": True,
            "approval": approval, "description": description, "scanner": scanner,
            "selection_reason": reason or f"{name} configured from Stage Library." if adapter == "scan" else None,
        }
        return {"id": item_id, "name": name, "category": category, "phase": phase, "adapter": adapter,
                "stage_kind": stage_kind, "scanner": scanner, "available": available, "reason": reason,
                "description": description, "template": stage_payload}

    items = [
        entry("checkout", "Initialization", "Core CI", 1, "checkout", "initialization",
              available=False, reason="Exactly one initialization stage ('checkout') is required automatically.",
              description="Pinned commit verification and workspace checkout."),
        entry("dep-install", "Dependency Installation", "Core CI", 1, "build", "dependency_install",
              commands=[build["install"]] if build.get("install") else ["echo 'No install command configured'"],
              available=bool(build.get("install")),
              reason="" if build.get("install") else "Configure an install command in Project Settings to enable.",
              description="Restore project dependencies using the detected package manager."),
        entry("app-build", "Application Build", "Core CI", 2, "build", "application_build",
              commands=[build["build"]] if build.get("build") else ["echo 'Configure build command'"],
              description="Compile or bundle application binaries and static assets."),
        entry("unit-test", "Unit Testing", "Testing", 3, "test", "unit_test",
              commands=[build["test"]] if build.get("test") else ["pytest" if base_runtime == "python" else "npm test"],
              description="Run unit test suites with structured JUnit/TAP/Go JSON reporting."),
        entry("integration-test", "Integration Testing", "Testing", 3, "test", "integration_test",
              commands=[build.get("test") or "npm run test:integration"], deps=["build-1"],
              description="Execute isolated integration suites after application build succeeds."),
        entry("custom-cmd", "Custom Commands", "Core CI", 2, "build", "custom",
              commands=["echo 'Run project custom step'"],
              description="Run an approved workspace command inside the pinned runtime container."),
        entry("scan-semgrep", "Semgrep", "Source Security", 4, "scan", "scanner", scanner="semgrep",
              description="Static source code SAST across JavaScript, TypeScript, Python, Go, and Java."),
        entry("scan-bandit", "Bandit", "Source Security", 4, "scan", "scanner", scanner="bandit",
              available="python" in langs,
              reason="" if "python" in langs else "Recommended when Python source files are detected.",
              description="Python AST security analyzer for common vulnerabilities."),
        entry("scan-gosec", "Gosec", "Source Security", 4, "scan", "scanner", scanner="gosec",
              available="go" in langs,
              reason="" if "go" in langs else "Recommended when a Go module (go.mod) is detected.",
              description="Go AST security inspector."),
        entry("scan-gitleaks", "Gitleaks", "Source Security", 4, "scan", "scanner", scanner="gitleaks",
              description="Git history and workspace secret/token detection with redaction."),
        entry("scan-trivy", "Trivy", "Source Security", 4, "scan", "scanner", scanner="trivy",
              description="Dependency, lockfile, and IaC misconfiguration vulnerability scan."),
        entry("scan-grype", "Grype", "Container Security", 5, "scan", "scanner", scanner="grype",
              description="Package & SBOM vulnerability matching against advisory feeds."),
        entry("scan-hadolint", "Hadolint", "Container Security", 5, "scan", "scanner", scanner="hadolint",
              available=has_dockerfile,
              reason="" if has_dockerfile else "Requires a Dockerfile in the repository.",
              description="Dockerfile best-practice and base-image policy linter."),
        entry("scan-zap", "OWASP ZAP", "Dynamic Security", 6, "scan", "scanner", scanner="zap",
              available=has_dockerfile,
              reason="" if has_dockerfile else "Requires a Dockerfile/preview container to scan.",
              description="Passive dynamic security baseline against an isolated loopback preview."),
        entry("scan-snyk", "Optional Snyk", "Source Security", 4, "scan", "scanner", scanner="snyk",
              available=snyk_enabled,
              reason="" if snyk_enabled else "Requires SNYK_TOKEN secret synced and Snyk enabled.",
              description="Authenticated Snyk dependency and license analysis."),
        entry("docker-build", "Docker Image Building", "Container Security", 5, "package", "docker_build",
              available=has_dockerfile, deps=["build-1"],
              reason="" if has_dockerfile else "Requires a Dockerfile in the repository.",
              commands=["docker build -t app:${GITHUB_SHA} ."] if has_dockerfile else [],
              description="Build an immutable OCI container image and capture content digest."),
        entry("scan-syft", "SBOM Generation (Syft)", "Release & Governance", 7, "scan", "scanner", scanner="syft",
              description="Generate CycloneDX and SPDX Software Bill of Materials."),
        entry("policy-gate", "Security Policy Gate", "Release & Governance", 7, "package", "policy_gate",
              deps=["checkout"], tools=["Severity & Coverage Gate"],
              description="Enforce mandatory scanner coverage and fail-closed severity thresholds."),
        entry("approval-gate", "Human Approval Gate", "Deployment", 8, "deploy", "approval_gate",
              deps=["release"], approval=True, available=has_target,
              reason="" if has_target else "Configure an environment deployment target first.",
              description="Require independent manager approval before promotion."),
        entry("artifact-publish", "Artifact Publishing", "Release & Governance", 7, "package", "artifact_publish",
              deps=["build-1"], description="Publish immutable build outputs with SHA-256 provenance."),
        entry("registry-publish", "Registry Publishing", "Release & Governance", 7, "package", "registry_publish",
              available=has_dockerfile, deps=["build-1"],
              reason="" if has_dockerfile else "Requires a Dockerfile and container build.",
              description="Push verified image digest to configured OCI container registry."),
        entry("release-package", "Release Packaging", "Release & Governance", 7, "package", "release_packaging",
              deps=["build-1"], description="Create signed release bundle and provenance inventory."),
        entry("deploy", "Deployment", "Deployment", 8, "deploy", "deployment",
              deps=["release"], approval=True, available=has_target,
              reason="" if has_target else "Enroll a deployment target in Environments first.",
              description="OIDC-authorized deployment using short-lived scoped lease."),
        entry("health-verify", "Health Verification", "Deployment", 8, "test", "health_verify",
              deps=["deploy"], available=has_target,
              reason="" if has_target else "Requires an enrolled deployment target with health probes.",
              commands=["curl -fsS http://127.0.0.1:8080/health"],
              description="Post-deployment HTTP/readiness verification reported to platform."),
    ]
    return items
