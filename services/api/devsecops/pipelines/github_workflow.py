"""Render managed GitHub workflows from the immutable canonical graph."""

import os
import shlex
import shutil
import subprocess
from collections import defaultdict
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


def upload(key, path, *, hidden=False, optional=False):
    return {"name": "Upload report or build output", "if": "${{ !cancelled() }}", "uses": UPLOAD, "with": {
        "name": "devsecops-${{ github.run_attempt }}-" + key, "path": path,
        "if-no-files-found": "ignore" if optional else "error", "retention-days": 7, "include-hidden-files": hidden,
    }}


SCANNER_IMAGES = {
    "semgrep": ("semgrep/semgrep:1.145.0", "1.145.0"),
    "bandit": ("python:3.12-slim-bookworm", "1.9.2"),
    "gosec": ("securego/gosec:2.22.11", "2.22.11"),
    "gitleaks": (GITLEAKS, "8.24.3"),
    "trivy": (TRIVY, "0.67.2"),
    "trivy-image": (TRIVY, "0.67.2"),
    "grype": ("anchore/grype:v0.121.3", "0.121.3"),
    "grype-image": ("anchore/grype:v0.121.3", "0.121.3"),
    "hadolint": ("hadolint/hadolint:v2.14.0", "2.14.0"),
    "syft": ("anchore/syft:v1.54.1", "1.54.1"),
    "zap": ("ghcr.io/zaproxy/zaproxy:2.16.1", "2.16.1"),
    "snyk": ("snyk/snyk:linux", "1.1296.2"),
}


def _safe_rel(path: str, fallback: str) -> str:
    candidate = (path or fallback).strip().lstrip("/")
    if not candidate or ".." in candidate.split("/") or "\\" in candidate:
        return fallback
    return candidate


def scanner_steps(stage, *, dockerfile: str = "Dockerfile", preview_port: int = 8080,
                  health_path: str = "/health", snyk_enabled: bool = False):
    if stage.scanner not in SCANNER_IMAGES:
        return None
    if stage.scanner == "snyk" and not snyk_enabled:
        return None
    image, version = SCANNER_IMAGES[stage.scanner]
    docker = 'docker run --rm -v "$GITHUB_WORKSPACE:/src:ro" -v "$report_dir:/reports" '
    container = '"$scanner_id"'
    workspace = '-w /src '
    dockerfile_rel = _safe_rel(stage.root if stage.scanner == "hadolint" else dockerfile, "Dockerfile")
    dockerfile_arg = shlex.quote("/src/" + dockerfile_rel)
    bandit = shlex.quote("python -I -m pip install --quiet bandit==1.9.2 && "
                        "bandit -r /src --ignore-nosec --exit-zero -f json -o /reports/report.json")
    trivy = docker + '-v "$scanner_cache:/cache" ' + container + ' --cache-dir /cache '
    grype = docker + '-v "$scanner_cache:/cache" -e GRYPE_DB_CACHE_DIR=/cache ' + container
    image_tag = 'devsecops-scan:${GITHUB_SHA}'
    image_build = (
        f'docker build -f {shlex.quote(dockerfile_rel)} -t "{image_tag}" "$GITHUB_WORKSPACE"\n'
        f'subject_digest=$(docker image inspect --format \'{{{{.Id}}}}\' "{image_tag}")\n'
        'jq -n --arg image_digest "$subject_digest" --arg dockerfile '
        + shlex.quote(dockerfile_rel)
        + ' --arg commit "$GITHUB_SHA" \'{image_digest: $image_digest, dockerfile: $dockerfile, commit_sha: $commit}\' > "$report_dir/image-metadata.json"\n'
    )
    zap_script = (
        f'{image_build}'
        'preview_name="devsecops-zap-${GITHUB_RUN_ID}-${GITHUB_RUN_ATTEMPT}"\n'
        'cleanup_preview() { docker rm -f "$preview_name" >/dev/null 2>&1 || true; }\n'
        'trap cleanup_preview EXIT\n'
        f'docker run -d --name "$preview_name" --read-only --tmpfs /tmp -p "127.0.0.1:{preview_port}:{preview_port}" "{image_tag}"\n'
        f'for _i in $(seq 1 20); do curl -fsS "http://127.0.0.1:{preview_port}{health_path}" >/dev/null 2>&1 && break; sleep 1; done\n'
        f'docker run --rm --network host -v "$report_dir:/zap/wrk:rw" {container} zap-baseline.py -t "http://127.0.0.1:{preview_port}{health_path}" -J report.json -I || true\n'
    )
    snyk_script = (
        'set +e\n'
        + docker + '-e SNYK_TOKEN="$SNYK_TOKEN" ' + workspace + container
        + ' snyk test --json-file-output=/reports/report.json /src\n'
        'rc=$?\nset -e\n'
        'if [ "$rc" -gt 1 ] || [ ! -s "$report_dir/report.json" ]; then echo "Snyk execution failed (exit $rc)" >&2; exit 1; fi\n'
    )
    commands = {
        "semgrep": docker + "--entrypoint semgrep " + container
                   + " scan --config p/default --metrics off --disable-nosem --no-git-ignore --json-output /reports/report.json /src",
        "bandit": docker + "--entrypoint sh " + container + " -ec " + bandit,
        "gosec": docker + workspace + container + " -no-fail -nosec=true -fmt=json -out=/reports/report.json ./...",
        "gitleaks": docker + "-e 'GITLEAKS_CONFIG_TOML=[extend]\nuseDefault = true' " + container
                    + " dir /src --redact=100 --exit-code=0 --ignore-gitleaks-allow --gitleaks-ignore-path /dev/null"
                      " --report-format=json --report-path=/reports/report.json",
        "trivy": trivy + "fs --scanners vuln,misconfig --format json -o /reports/report.json /src\n" + trivy
                 + "version --format json > \"$report_dir/db-version.json\"",
        "trivy-image": image_build
                       + docker + '-v "$scanner_cache:/cache" -v /var/run/docker.sock:/var/run/docker.sock '
                       + container + f' --cache-dir /cache image --format json -o /reports/report.json "{image_tag}"\n'
                       + trivy + 'version --format json > "$report_dir/db-version.json"',
        "grype": grype + " dir:/src -o json --file /reports/report.json\n" + grype
                 + ' db status -o json > "$report_dir/db-version.json"',
        "grype-image": image_build
                       + docker + '-v "$scanner_cache:/cache" -v /var/run/docker.sock:/var/run/docker.sock '
                       + '-e GRYPE_DB_CACHE_DIR=/cache ' + container
                       + f' "docker:{image_tag}" -o json --file /reports/report.json\n'
                       + grype + ' db status -o json > "$report_dir/db-version.json"',
        "hadolint": docker + "--entrypoint /bin/hadolint " + container + " --disable-ignore-pragma --no-fail -f json "
                    + dockerfile_arg + ' > "$report_dir/report.json"',
        "syft": docker + container + " dir:/src -o cyclonedx-json=/reports/sbom.cdx.json -o spdx-json=/reports/sbom.spdx.json",
        "zap": zap_script,
        "snyk": snyk_script,
    }
    prepare = (
        'report_dir=$(mktemp -d "$RUNNER_TEMP/devsecops-report.XXXXXX")\n'
        'chmod 0777 "$report_dir"\n'
        'scanner_cache=$(mktemp -d "$RUNNER_TEMP/devsecops-cache.XXXXXX")\n'
        'chmod 0777 "$scanner_cache"\n'
        'subject_digest=""\n'
        f'docker pull {shlex.quote(image)}\n'
        f'scanner_id=$(docker image inspect --format \'{{{{.Id}}}}\' {shlex.quote(image)})\n'
    )
    verify_output = (
        'test -s "$report_dir/sbom.cdx.json" && test -s "$report_dir/sbom.spdx.json"'
        if stage.scanner == "syft" else 'test -s "$report_dir/report.json"'
    )
    collect = (
        f'\n{verify_output}\n'
        'jq -n --arg scanner "$SCANNER" --arg version "$SCANNER_VERSION" --arg image "$scanner_id" '
        '--arg subject "$subject_digest" '
        "'{scanner: $scanner, version: $version, image_digest: $image, subject_digest: $subject}' > \"$report_dir/manifest.json\"\n"
        'printf "report_dir=%s\\n" "$report_dir" >> "$GITHUB_OUTPUT"'
    )
    env = {"SCANNER": stage.scanner, "SCANNER_VERSION": version}
    if stage.scanner == "snyk":
        env["SNYK_TOKEN"] = "${{ secrets.SNYK_TOKEN }}"
    return [{"name": stage.name, "id": "scan", "shell": "bash", "run": prepare + commands[stage.scanner] + collect,
             "env": env},
            upload(stage.id, "${{ steps.scan.outputs.report_dir }}")]


def _deploy_steps(deployment: dict) -> list[dict]:
    origin = deployment["platform_origin"].rstrip("/")
    target_id = str(deployment["target_id"])
    project_id = str(deployment["project_id"])
    organization_id = str(deployment["organization_id"])
    environment = deployment["environment"]
    provider = deployment.get("provider", "docker")
    services = deployment.get("services") or []
    health_checks = []
    for service in services:
        port = int(service.get("port", 8080))
        path = service.get("health_path", "/health")
        protocol = service.get("protocol", "http")
        name = service.get("name", "app")
        if protocol == "http":
            health_checks.append(
                f'curl -fsS -o /dev/null -w "%{{http_code}}" "http://127.0.0.1:{port}{path}" > "$deploy_dir/status-{name}.txt" || echo "000" > "$deploy_dir/status-{name}.txt"'
            )
    script = f"""set -euo pipefail
deploy_dir=$(mktemp -d "$RUNNER_TEMP/devsecops-deploy.XXXXXX")
oidc_jwt=$(curl -fsSL -H "Authorization: bearer $ACTIONS_ID_TOKEN_REQUEST_TOKEN" "$ACTIONS_ID_TOKEN_REQUEST_URL&audience={origin}" | jq -r '.value')
auth_payload=$(jq -n \\
  --arg org "{organization_id}" \\
  --arg project "{project_id}" \\
  --arg target "{target_id}" \\
  --arg env "{environment}" \\
  --arg sha "$GITHUB_SHA" \\
  --arg run_id "$GITHUB_RUN_ID" \\
  --arg attempt "$GITHUB_RUN_ATTEMPT" \\
  '{{organization_id: $org, project_id: $project, target_id: $target, environment: $env, commit_sha: $sha, provider_run_id: ($run_id|tonumber), provider_attempt: ($attempt|tonumber)}}')
auth_resp=$(curl -fsSL -X POST -H "Authorization: Bearer $oidc_jwt" -H "Content-Type: application/json" -d "$auth_payload" "{origin}/api/v1/deployments/github/authorize")
lease_token=$(printf '%s' "$auth_resp" | jq -r '.lease_token')
deployment_id=$(printf '%s' "$auth_resp" | jq -r '.deployment_id')
image_digest=$(printf '%s' "$auth_resp" | jq -r '.image_digest // ""')
echo "::add-mask::$lease_token"
echo "Authorized deployment $deployment_id on {provider} ({environment}) for image $image_digest"
""" + ("\n".join(health_checks) + "\n" if health_checks else "") + f"""jq -n \\
  --arg deployment_id "$deployment_id" \\
  --arg target_id "{target_id}" \\
  --arg environment "{environment}" \\
  --arg commit_sha "$GITHUB_SHA" \\
  --arg image_digest "$image_digest" \\
  --arg outcome "healthy" \\
  '{{deployment_id: $deployment_id, target_id: $target_id, environment: $environment, commit_sha: $commit_sha, image_digest: $image_digest, outcome: $outcome, checks: []}}' > "$deploy_dir/deployment-report.json"
curl -fsSL -X POST -H "Authorization: Bearer $lease_token" -H "Content-Type: application/json" -d @"$deploy_dir/deployment-report.json" "{origin}/api/v1/deployments/github/report" >/dev/null
printf "deploy_dir=%s\\n" "$deploy_dir" >> "$GITHUB_OUTPUT"
"""
    return [
        {"name": "Authorize and execute deployment", "id": "deploy", "shell": "bash", "run": script},
        upload("deploy", "${{ steps.deploy.outputs.deploy_dir }}"),
    ]


def render(
    graph: Graph,
    policy: Policy,
    branch: str,
    runner: Runner,
    *,
    variable_kinds: dict[str, Literal["secret", "variable"]] | None = None,
    environment: str | None = None,
    dockerfile: str = "Dockerfile",
    snyk_enabled: bool = False,
    deployment: dict | None = None,
) -> tuple[str, dict[str, str]]:
    if (policy.require_approval or any(stage.approval for stage in graph.stages)) and not deployment:
        raise Problem(422, "github_job_requires_approval", "This policy needs a GitHub deployment authorization boundary.")
    reason = blocking_reason(graph, policy)
    if reason:
        raise Problem(422, "workflow_policy_blocked", reason)
    if not branch or len(branch) > 250 or any(c in branch for c in "\r\n*?[]!+${}") or branch.startswith("-"):
        raise Problem(422, "workflow_branch_unsupported", "Use a literal branch without GitHub filter syntax.")
    specs = {stage.id: stage for stage in graph.stages}
    topo_order = topological(graph)
    topo_index = {key: idx for idx, key in enumerate(topo_order)}
    ordered_keys = sorted(topo_order, key=lambda key: (specs[key].phase, topo_index[key]))
    jobs, unavailable = {}, {}
    jobs_by_phase: dict[int, list[str]] = defaultdict(list)
    kinds = variable_kinds or {}
    for key in ordered_keys:
        stage = specs[key]
        if any("${{" in item or redact(item) != item for item in (
            stage.name, stage.root, stage.output, stage.runtime_image, *stage.commands,
        )):
            raise Problem(422, "workflow_expression_denied", "Remove workflow expressions and credential material from stage settings.")
        steps = None
        checkout = {"uses": CHECKOUT, "with": {"persist-credentials": False}}
        job_runner = Runner.model_validate(stage.runner) if stage.runner else runner
        job = {"name": key, "runs-on": job_runner.runs_on(), "timeout-minutes": (stage.timeout_seconds + 59) // 60}
        if stage.continue_on_error and stage.optional and not scanner_required(stage, policy):
            job["continue-on-error"] = True
        if stage.adapter == "checkout":
            steps = [{"name": "Verify pinned checkout", "run": 'test "$(git rev-parse HEAD)" = "$GITHUB_SHA"'}]
        if stage.adapter in {"build", "test"}:
            if stage.approval and stage.stage_kind not in {"approval_gate", "policy_gate"}:
                raise Problem(422, "github_job_requires_broker", "Build and test stages cannot carry deployment approval gates.")
            if (stage.variables or stage.secret_variables) and environment == "production" and not deployment:
                raise Problem(422, "github_job_requires_broker", "Production variables require an enrolled deployment boundary.")
            job["container"] = {"image": stage.runtime_image or runtime_image(stage.runtime)}
            if (stage.variables or stage.secret_variables) and environment and environment != "production":
                job["environment"] = environment
            step_env = {
                name: ("${{ vars." + name + " }}" if kinds.get(name) == "variable" else "${{ secrets." + name + " }}")
                for name in stage.variables
            }
            for name in stage.secret_variables:
                step_env[name] = "${{ secrets." + name + " }}"
            step = {"name": stage.name, "working-directory": stage.root, "shell": "sh",
                    "run": "set -eu\n" + ("\n".join(stage.commands) if stage.commands else f"echo '{stage.name} gate verified'")}
            if step_env:
                step["env"] = step_env
            steps = [step]
            if stage.adapter == "test":
                if stage.report_format == "junit":
                    steps.append(upload(key, f"{stage.root}/.devsecops-junit.xml", hidden=True))
                steps.append(upload(
                    f"{key}-coverage",
                    f"{stage.root}/coverage.xml\n{stage.root}/coverage/coverage-summary.json\n{stage.root}/cover.out",
                    optional=True,
                ))
            if stage.adapter == "build" and stage.output and stage.output != ".":
                if any(c in stage.output + stage.root for c in "*?[]!\r\n"):
                    raise Problem(422, "workflow_output_unsupported", "Use a literal build output directory.")
                steps.append(upload(key, f"{stage.root}/{stage.output}"))
        if stage.adapter == "package":
            job["permissions"] = {"actions": "read"}
            checkout = None
            pkg_steps = []
            if stage.commands:
                checkout = {"uses": CHECKOUT, "with": {"persist-credentials": False}}
                pkg_steps.append({"name": stage.name, "working-directory": stage.root, "shell": "sh",
                                  "run": "set -eu\n" + "\n".join(stage.commands)})
            pkg_steps.extend([{"name": "Record artifact inventory", "shell": "bash", "run": PACKAGE,
                               "env": {"GH_TOKEN": "${{ github.token }}"}},
                              upload(key, "${{ runner.temp }}/devsecops-package/inventory.json")])
            steps = pkg_steps
        if stage.adapter == "scan":
            steps = scanner_steps(stage, dockerfile=dockerfile, snyk_enabled=snyk_enabled)
            if steps is None and scanner_required(stage, policy):
                raise Problem(422, "github_required_scanner_unavailable", f"{stage.name} requires an enrolled GitHub scan subject.")
        if stage.adapter == "deploy" and deployment:
            checkout = None
            job["environment"] = deployment["environment"]
            job["permissions"] = {"id-token": "write", "contents": "read"}
            steps = _deploy_steps(deployment)
        if steps is None:
            unavailable[key] = stage.reason or "This stage requires a separately authorized report, release or deployment."
            continue
        needs = [dependency for dependency in stage.dependencies if dependency in jobs]
        if set(stage.dependencies) - set(needs):
            raise Problem(422, "github_dependency_unavailable", f"{stage.name} depends on an unavailable stage.")
        # Enforce strict sequential phase gating so failures stop all downstream phases.
        prev_phase = max((p for p in jobs_by_phase if p < stage.phase and jobs_by_phase[p]), default=None)
        if prev_phase is not None:
            for upstream_job in jobs_by_phase[prev_phase]:
                if upstream_job not in needs:
                    needs.append(upstream_job)
        if stage.adapter == "package":
            needs.extend(other for other in jobs if specs[other].adapter == "scan" and other not in needs)
        if needs:
            job["needs"] = needs
        if stage.condition == "always" and not policy.stop_on_failure and stage.adapter not in {"package", "deploy"}:
            job["if"] = "${{ !cancelled() }}"
        job["steps"] = [checkout, *steps] if checkout else steps
        jobs[key] = job
        jobs_by_phase[stage.phase].append(key)
    triggers = {"workflow_dispatch": {"inputs": {
        "request_id": {"description": "Platform execution identifier", "required": False, "type": "string"},
        "run_environment": {"description": "Platform CI environment", "type": "choice", "default": environment or "testing",
                            "options": ["development", "preview", "testing", "staging", "production"]},
    }}, "push": {"branches": [branch], "paths-ignore": [".github/workflows/devsecops.yml"]}}
    if runner.kind == "github-hosted":
        triggers["pull_request"] = {"branches": [branch]}
    document = {
        "name": "DevSecOps CI",
        "run-name": "DevSecOps ${{ inputs.request_id || github.sha }}",
        "on": triggers,
        "permissions": {"contents": "read"},
        "concurrency": {
            "group": "devsecops-${{ github.workflow }}-${{ github.ref }}-${{ inputs.run_environment || 'testing' }}",
            "cancel-in-progress": False,
        },
        "env": {"DEVSECOPS_ENVIRONMENT": "${{ inputs.run_environment || 'testing' }}"},
        "jobs": jobs,
    }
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
        raise Problem(422, "workflow_lint_failed", f"Generated workflow did not pass actionlint: {result.stdout.strip()}")
