"""Render managed GitHub workflows from the immutable canonical graph."""

import os
import shlex
import shutil
import subprocess
from typing import Literal

import yaml
from pydantic import Field

from ..agents.contracts import redact
from ..errors import Problem
from .export import CHECKOUT, WorkflowDumper, validate_workflow
from .graph import Contract, Graph, Policy, blocking_reason, scanner_required, topological
from .runtimes import runtime_image

WORKFLOW_PATH = ".github/workflows/devsecops.yml"
UPLOAD = "actions/upload-artifact@ea165f8d65b6e75b540449e92b4886f43607fa02"
GITLEAKS = "ghcr.io/gitleaks/gitleaks:v8.24.3@sha256:e1b35e12a8c6fa8901f060459cfb6b2fc4c484d3afbe3b029733a3bbfab07055"
TRIVY = "aquasec/trivy:0.67.2@sha256:e2b22eac59c02003d8749f5b8d9bd073b62e30fefaef5b7c8371204e0a4b0c08"

PACKAGE = """mkdir -p "$RUNNER_TEMP/devsecops-package"
gh api "repos/$GITHUB_REPOSITORY/actions/runs/$GITHUB_RUN_ID/artifacts?per_page=100" |
  jq --arg p "devsecops-$GITHUB_RUN_ATTEMPT-" '{artifacts: [.artifacts[] | select(.name | startswith($p)) | {id, name, digest, size_in_bytes}]}' > "$RUNNER_TEMP/devsecops-package/inventory.json"
"""

class Runner(Contract):
    kind: Literal["github-hosted", "self-hosted"] = "github-hosted"
    group: str | None = Field(default=None, min_length=1, max_length=80, pattern=r"^[A-Za-z0-9_. -]+$")

    def runs_on(self):
        if self.kind == "github-hosted" and self.group is None:
            return "ubuntu-24.04"
        if self.kind == "self-hosted" and self.group:
            return {"group": self.group, "labels": ["self-hosted", "linux", "x64"]}
        raise Problem(422, "invalid_github_runner", "Self-hosted execution requires a dedicated runner group.")


def upload(key, path, *, hidden=False):
    return {"name": "Upload report or build output", "if": "${{ !cancelled() }}", "uses": UPLOAD, "with": {
        "name": "devsecops-${{ github.run_attempt }}-" + key, "path": path,
        "if-no-files-found": "error", "retention-days": 7, "include-hidden-files": hidden,
    }}


SCANNER_IMAGES = {
    "semgrep": ("semgrep/semgrep:1.145.0", "1.145.0"),
    "bandit": ("python:3.12-slim-bookworm", "1.9.2"),
    "gosec": ("securego/gosec:2.22.11", "2.22.11"),
    "gitleaks": (GITLEAKS, "8.24.3"),
    "trivy": (TRIVY, "0.67.2"),
    "grype": ("anchore/grype:v0.121.3", "0.121.3"),
    "hadolint": ("hadolint/hadolint:v2.14.0", "2.14.0"),
    "syft": ("anchore/syft:v1.54.1", "1.54.1"),
}


def scanner_steps(stage):
    if stage.scanner not in SCANNER_IMAGES:
        return None
    image, version = SCANNER_IMAGES[stage.scanner]
    docker = 'docker run --rm -v "$GITHUB_WORKSPACE:/src:ro" -v "$report_dir:/reports" '
    container = '"$scanner_id"'
    workspace = '-w /src '
    dockerfile = shlex.quote("/src/" + stage.root)
    bandit = shlex.quote("python -I -m pip install --quiet bandit==1.9.2 && "
                        "bandit -r /src --ignore-nosec --exit-zero -f json -o /reports/report.json")
    trivy = docker + '-v "$scanner_cache:/cache" ' + container + ' --cache-dir /cache '
    grype = docker + '-v "$scanner_cache:/cache" -e GRYPE_DB_CACHE_DIR=/cache ' + container
    commands = {
        "semgrep": docker + "--entrypoint semgrep " + container
                   + " scan --config p/default --metrics off --disable-nosem --no-git-ignore --json-output /reports/report.json /src",
        "bandit": docker + "--entrypoint sh " + container + " -ec " + bandit,
        "gosec": docker + workspace + container + " -no-fail -nosec=true -fmt=json -out=/reports/report.json ./...",
        "gitleaks": docker + "-e 'GITLEAKS_CONFIG_TOML=[extend]\nuseDefault = true' " + container
                    + " dir /src --redact=100 --exit-code=0 --ignore-gitleaks-allow --gitleaks-ignore-path /dev/null"
                      " --report-format=json --report-path=/reports/report.json",
        "trivy": trivy + "fs --scanners vuln --format json -o /reports/report.json /src\n" + trivy
                 + "version --format json > \"$report_dir/db-version.json\"",
        "grype": grype + " dir:/src -o json --file /reports/report.json\n" + grype
                 + ' db status -o json > "$report_dir/db-version.json"',
        "hadolint": docker + "--entrypoint /bin/hadolint " + container + " --disable-ignore-pragma --no-fail -f json "
                    + dockerfile + ' > "$report_dir/report.json"',
        "syft": docker + container + " dir:/src -o cyclonedx-json=/reports/sbom.cdx.json -o spdx-json=/reports/sbom.spdx.json",
    }
    prepare = (
        'report_dir=$(mktemp -d "$RUNNER_TEMP/devsecops-report.XXXXXX")\n'
        'chmod 0777 "$report_dir"\n'
        'scanner_cache=$(mktemp -d "$RUNNER_TEMP/devsecops-cache.XXXXXX")\n'
        'chmod 0777 "$scanner_cache"\n'
        f'docker pull {shlex.quote(image)}\n'
        f'scanner_id=$(docker image inspect --format \'{{{{.Id}}}}\' {shlex.quote(image)})\n'
    )
    collect = ('\njq -n --arg scanner "$SCANNER" --arg version "$SCANNER_VERSION" --arg image "$scanner_id" '
               "'{scanner: $scanner, version: $version, image_digest: $image}' > \"$report_dir/manifest.json\"\n"
               'printf "report_dir=%s\\n" "$report_dir" >> "$GITHUB_OUTPUT"')
    return [{"name": stage.name, "id": "scan", "shell": "bash", "run": prepare + commands[stage.scanner] + collect,
             "env": {"SCANNER": stage.scanner, "SCANNER_VERSION": version}},
            upload(stage.id, "${{ steps.scan.outputs.report_dir }}")]

def render(graph: Graph, policy: Policy, branch: str, runner: Runner) -> tuple[str, dict[str, str]]:
    if policy.require_approval or any(stage.approval for stage in graph.stages):
        raise Problem(422, "github_job_requires_approval", "This policy needs a GitHub deployment authorization boundary.")
    reason = blocking_reason(graph, policy)
    if reason:
        raise Problem(422, "workflow_policy_blocked", reason)
    if not branch or len(branch) > 250 or any(c in branch for c in "\r\n*?[]!+${}") or branch.startswith("-"):
        raise Problem(422, "workflow_branch_unsupported", "Use a literal branch without GitHub filter syntax.")
    specs = {stage.id: stage for stage in graph.stages}
    jobs, unavailable = {}, {}
    for key in topological(graph):
        stage = specs[key]
        if any("${{" in item or redact(item) != item for item in (
            stage.name, stage.root, stage.output, stage.runtime_image, *stage.commands,
        )):
            raise Problem(422, "workflow_expression_denied", "Remove workflow expressions and credential material from stage settings.")
        steps = None
        checkout = {"uses": CHECKOUT, "with": {"persist-credentials": False}}
        job = {"name": key, "runs-on": runner.runs_on(), "timeout-minutes": (stage.timeout_seconds + 59) // 60}
        if stage.adapter == "checkout":
            steps = [{"name": "Verify pinned checkout", "run": 'test "$(git rev-parse HEAD)" = "$GITHUB_SHA"'}]
        if stage.adapter in {"build", "test"}:
            if stage.approval or stage.variables:
                raise Problem(422, "github_job_requires_broker", "This stage requires a platform approval or managed variable lease.")
            job["container"] = {"image": stage.runtime_image or runtime_image(stage.runtime)}
            steps = [{"name": stage.name, "working-directory": stage.root, "shell": "sh",
                      "run": "set -eu\n" + "\n".join(stage.commands)}]
            if stage.adapter == "test" and stage.report_format == "junit":
                steps.append(upload(key, f"{stage.root}/.devsecops-junit.xml", hidden=True))
            if stage.adapter == "build" and stage.output and stage.output != ".":
                if any(c in stage.output + stage.root for c in "*?[]!\r\n"):
                    raise Problem(422, "workflow_output_unsupported", "Use a literal build output directory.")
                steps.append(upload(key, f"{stage.root}/{stage.output}"))
        if stage.adapter == "package":
            job["permissions"] = {"actions": "read"}
            checkout = None
            steps = [{"name": "Record artifact inventory", "shell": "bash", "run": PACKAGE,
                      "env": {"GH_TOKEN": "${{ github.token }}"}},
                     upload(key, "${{ runner.temp }}/devsecops-package/inventory.json")]
        if stage.adapter == "scan":
            steps = scanner_steps(stage)
            if steps is None and scanner_required(stage, policy):
                raise Problem(422, "github_required_scanner_unavailable", f"{stage.name} requires an enrolled GitHub scan subject.")
        if steps is None:
            unavailable[key] = stage.reason or "This stage requires a separately authorized report, release or deployment."
            continue
        needs = [dependency for dependency in stage.dependencies if dependency in jobs]
        if set(stage.dependencies) - set(needs):
            raise Problem(422, "github_dependency_unavailable", f"{stage.name} depends on an unavailable stage.")
        if stage.adapter == "package":
            needs.extend(other for other in jobs if specs[other].adapter == "scan" and other not in needs)
        if needs:
            job["needs"] = needs
        if stage.condition == "always" and not policy.stop_on_failure and stage.adapter != "package":
            job["if"] = "${{ !cancelled() }}"
        job["steps"] = [checkout, *steps] if checkout else steps
        jobs[key] = job
    triggers = {"workflow_dispatch": {"inputs": {
        "request_id": {"description": "Platform execution identifier", "required": False, "type": "string"},
        "run_environment": {"description": "Platform CI environment", "type": "choice", "default": "testing",
                            "options": ["development", "preview", "testing", "staging"]},
    }}, "push": {"branches": [branch]}}
    if runner.kind == "github-hosted":
        triggers["pull_request"] = {"branches": [branch]}
    document = {"name": "DevSecOps CI", "run-name": "DevSecOps ${{ inputs.request_id || github.sha }}",
                "on": triggers, "permissions": {"contents": "read"},
                "env": {"DEVSECOPS_ENVIRONMENT": "${{ inputs.run_environment || 'testing' }}"}, "jobs": jobs}
    return yaml.dump(document, Dumper=WorkflowDumper, sort_keys=False, allow_unicode=True), unavailable


def lint(raw: str) -> None:
    validate_workflow(raw, "github")
    binary = shutil.which(os.getenv("ACTIONLINT_PATH", "actionlint"))
    if not binary:
        raise Problem(503, "actionlint_unavailable", "Install actionlint in the platform API image to approve workflows.")
    try:
        result = subprocess.run([binary, "-no-color", "-shellcheck=", "-pyflakes=", "-"],
                                input=raw, text=True, capture_output=True, timeout=8, check=False)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise Problem(503, "actionlint_unavailable", "Workflow linting could not complete.") from exc
    if result.returncode:
        raise Problem(422, "workflow_lint_failed", "Generated workflow did not pass actionlint.")
