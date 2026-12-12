"""Native provider workflows for routine CI jobs."""

import shlex
from typing import Literal

import yaml

from ..errors import Problem
from .graph import Graph, Policy, topological
from .runtimes import runtime_image

Provider = Literal["github", "gitlab"]
# actions/checkout v4.2.2
CHECKOUT = "actions/checkout@11bd71901bbe5b1630ceea73d27597364c9af683"


class WorkflowDumper(yaml.SafeDumper):
    def ignore_aliases(self, data):
        return True


def _string(dumper, value):
    return dumper.represent_scalar("tag:yaml.org,2002:str", value, style="|" if "\n" in value else None)


WorkflowDumper.add_representer(str, _string)


def workflow(graph: Graph, policy: Policy, provider: Provider) -> str:
    order = topological(graph)
    specs = {stage.id: stage for stage in graph.stages}
    executable = {stage.id for stage in graph.stages if stage.adapter in {"build", "test"}}
    if not executable:
        raise Problem(422, "empty_workflow", "Add an executable build or test before exporting.")
    if policy.require_approval or policy.require_source_security or policy.require_container_security or (
        policy.required_scanners or policy.severity_threshold
    ) or any(
        stage.approval for stage in graph.stages
    ):
        raise Problem(422, "export_policy_blocked", "This workflow has platform-only approval or mandatory security gates.")
    if policy.require_tests and any(stage.phase == 3 and stage.adapter != "test" for stage in graph.stages):
        raise Problem(422, "export_policy_blocked", "The workflow is missing mandatory tests.")
    jobs = {}
    for key in order:
        if key not in executable:
            continue
        stage = specs[key]
        dependencies = set()
        queue = list(stage.dependencies)
        while queue:
            dependency = queue.pop()
            if dependency in executable:
                dependencies.add(dependency)
            else:
                queue.extend(specs[dependency].dependencies)
        needs = [item for item in order if item in dependencies]
        if provider == "github":
            if any("${{" in command for command in stage.commands):
                raise Problem(422, "workflow_expression_denied", "Commands cannot contain GitHub workflow expressions.")
            image = stage.runtime_image or runtime_image(stage.runtime)
            commands = "\n".join(stage.commands)
            job = {"name": f"{stage.name} · {stage.service}", "runs-on": ["self-hosted", "linux"],
                   "container": {"image": image}, "timeout-minutes": (stage.timeout_seconds + 59) // 60}
            if needs:
                job["needs"] = needs
            if stage.condition == "always":
                job["if"] = "${{ !cancelled() }}"
            job["steps"] = [
                {"uses": CHECKOUT, "with": {"persist-credentials": False}},
                {"name": stage.name, "working-directory": stage.root, "shell": "sh", "run": "set -eu\n" + commands},
            ]
            if stage.variables:
                job["steps"][1]["env"] = {name: "${{ secrets." + name + " }}" for name in stage.variables}
        else:
            job = {"stage": "ci", "image": stage.runtime_image or runtime_image(stage.runtime), "tags": ["devsecops-isolated"],
                   "timeout": f"{stage.timeout_seconds}s", "needs": needs,
                   "script": [f"cd -- {shlex.quote(stage.root)}", *stage.commands]}
            if stage.condition == "always":
                job["when"] = "always"
            if stage.retries:
                job["retry"] = {"max": min(2, stage.retries), "when": ["runner_system_failure"]}
        jobs[key] = job
    if provider == "github":
        document = {"name": "DevSecOps CI", "on": {"workflow_dispatch": {}},
                    "permissions": {"contents": "read"}, "jobs": jobs}
    else:
        document = {"stages": ["ci"], "workflow": {"rules": [{"if": '$CI_PIPELINE_SOURCE == "web"'},
                                                              {"if": '$CI_PIPELINE_SOURCE == "api"'}]}, **jobs}
    header = (
        "# Run only on isolated runners. Configure referenced variables in the provider.\n"
        "# Native provider export includes build and test jobs. Local optional scans stay on the platform.\n"
    )
    return header + yaml.dump(document, Dumper=WorkflowDumper, sort_keys=False, allow_unicode=True)


def validate_workflow(raw: str, provider: Provider) -> dict:
    # The editor validates formatting changes to the canonical workflow in the route.
    if len(raw.encode()) > 96_000:
        raise Problem(422, "workflow_too_large", "The workflow exceeds the editor limit.")
    try:
        if any(isinstance(item, yaml.tokens.AliasToken) for item in yaml.scan(raw)):
            raise ValueError("Aliases are unsupported")
        document = yaml.safe_load(raw)
    except (yaml.YAMLError, ValueError, RecursionError) as exc:
        raise Problem(422, "invalid_workflow", "The displayed YAML could not be parsed.") from exc
    if not isinstance(document, dict):
        raise Problem(422, "invalid_workflow", "The workflow must be a YAML mapping.")
    if provider == "github" and (not isinstance(document.get("jobs"), dict) or "on" not in document):
        raise Problem(422, "invalid_workflow", "GitHub requires a trigger and job mappings. Quote the YAML key on.")
    if provider == "gitlab" and (not isinstance(document.get("stages"), list) or "workflow" not in document):
        raise Problem(422, "invalid_workflow", "GitLab requires a stages list and workflow rules.")
    return document
