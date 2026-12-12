"""Canonical, provider-neutral Phase 3 execution graph."""

import re
from collections import defaultdict, deque
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

from ..errors import Problem
from ..scanning.catalog import LABELS, Scanner, selections
from .runtimes import runtime_image

Runtime = Literal["node", "python", "maven", "gradle", "go", "static"]
Adapter = Literal["checkout", "build", "test", "package", "scan", "unavailable"]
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

    @model_validator(mode="after")
    def boundaries(self):
        expected = {1: {"checkout"}, 2: {"build"}, 3: {"test"}, 4: {"scan"}, 5: {"scan"},
                    6: {"scan"}, 7: {"package", "scan"}}.get(self.phase, set())
        if self.adapter not in expected and self.adapter != "unavailable":
            raise ValueError("The adapter is invalid for this phase.")
        for path in (self.root, self.output):
            if path not in {"", "."} and (
                path.startswith("/") or "\\" in path or any(p in {"", ".", ".."} for p in path.split("/"))
                or any(ord(c) < 32 for c in path)
            ):
                raise ValueError("Stage paths must be repository relative.")
        if self.adapter in {"checkout", "package", "scan", "unavailable"} and (self.commands or self.variables):
            raise ValueError("This adapter cannot run arbitrary commands or receive application values.")
        if self.adapter in {"build", "test"} and not self.commands:
            raise ValueError("Executable build and test stages need a command.")
        if self.adapter == "scan" and (not self.scanner or not self.selection_reason):
            raise ValueError("Scan stages require an approved scanner and selection evidence.")
        if self.adapter == "unavailable" and not self.reason:
            raise ValueError("Unavailable stages need a visible reason.")
        if len(set(self.dependencies)) != len(self.dependencies) or len(set(self.variables)) != len(self.variables):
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
        if stage.id not in baseline_map and (not stage.optional or stage.adapter != "package"):
            raise Problem(422, "unsupported_optional_stage", "Only optional local packaging stages can be added.")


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


def generate(build: dict, evidence: dict, services: list[dict] | None = None, *, legacy: bool = False) -> Graph:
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
