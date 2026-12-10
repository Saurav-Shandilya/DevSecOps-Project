"""Fixed offline scanner invocations. Repository files are scanner input only."""

import hashlib
import json
import re
import time

MAX_REPORT = 1_550_000
COMMANDS = {
    "semgrep": ["semgrep", "scan", "--config", "/opt/devsecops/rules/local-sast.yml", "--metrics=off",
                "--disable-version-check", "--disable-nosem", "--no-git-ignore", "--jobs", "2", "--json", "/workspace"],
    "bandit": ["bandit", "-r", "/workspace", "-f", "json", "--exit-zero", "--ignore-nosec", "-q"],
    "gosec": ["gosec", "-fmt=json", "-no-fail", "-nosec=true", "-concurrency", "2", "./..."],
    "gitleaks": ["gitleaks", "dir", "/workspace", "--config", "/opt/devsecops/rules/gitleaks.toml",
                 "--gitleaks-ignore-path", "/opt/devsecops/rules/gitleaks.ignore", "--ignore-gitleaks-allow",
                 "--redact=100", "--no-banner", "--exit-code=0", "--report-format=json", "--report-path=/tmp/report.json"],
    "trivy": ["trivy", "fs", "--cache-dir", "/scanner-cache", "--cache-backend", "memory",
              "--scanners", "vuln", "--offline-scan", "--skip-db-update", "--skip-java-db-update", "--disable-telemetry",
              "--skip-version-check", "--parallel", "2", "--format", "json", "--no-progress", "/workspace"],
    "grype": ["grype", "dir:/workspace", "--output", "json", "--quiet"],
    "syft": ["syft", "scan", "dir:/workspace", "--source-name", "workspace", "--output", "cyclonedx-json", "--quiet"],
    "hadolint": ["hadolint", "--no-fail", "--disable-ignore-pragma", "--config", "/opt/devsecops/rules/hadolint.yaml",
                 "--format", "json"],
}
VERSION = {"gosec": ["-version"], "gitleaks": ["version"], "grype": ["version", "-o", "json"],
           "trivy": ["--cache-dir", "/scanner-db/trivy", "version", "--format", "json"],
           "syft": ["version", "-o", "json"]}
FIXED_RULES = {"semgrep": "/opt/devsecops/rules/local-sast.yml", "gitleaks": "/opt/devsecops/rules/gitleaks.toml",
               "hadolint": "/opt/devsecops/rules/hadolint.yaml"}
ENV = {
    "HOME": "/tmp", "XDG_CACHE_HOME": "/tmp/cache", "SEMGREP_SEND_METRICS": "off", "SEMGREP_VERSION_CHECK_URL": "",
    "GRYPE_DB_AUTO_UPDATE": "false", "GRYPE_DB_CACHE_DIR": "/scanner-db/grype",
    "GRYPE_CHECK_FOR_APP_UPDATE": "false", "SYFT_CHECK_FOR_APP_UPDATE": "false", "GOTOOLCHAIN": "local",
    "GOWORK": "off", "GOFLAGS": "-mod=readonly -p=2", "GOMAXPROCS": "2", "GOPROXY": "off",
    "GOSUMDB": "off", "GOCACHE": "/tmp/go-cache", "GOPATH": "/tmp/go",
}


def _metadata(scanner: str, version: bytes) -> tuple[str, str | None]:
    text = version.decode()
    database = None
    if scanner in {"trivy", "grype", "syft"}:
        info = json.loads(text)
        reported = info.get("Version") or info.get("version")
        if scanner == "trivy":
            database = (info.get("VulnerabilityDB") or {}).get("UpdatedAt")
        return str(reported or ""), database
    match = re.search(r"(?<![0-9])v?(\d+\.\d+\.\d+(?:[-+.][\w.-]+)?)\b", text)
    return match.group(1) if match else "", database


def perform(name: str, spec: dict, image_digest: str, run, deadline: float, *, subject=None) -> dict:
    scanner = spec["scanner"]
    provenance = {"scanner": scanner, "image_digest": image_digest}
    tool = scanner.removesuffix("-image")
    command = COMMANDS.get(tool)
    if subject:
        kind, digest = subject
        provenance["subject_digest"] = digest
        image = "/workspace/.devsecops-approved-image.tar"
        if tool == "grype":
            command = ["grype", f"{kind}:{image}", "--output", "json", "--quiet"]
        if tool == "trivy":
            command = ["trivy", "image", "--cache-dir", "/scanner-cache", "--cache-backend", "memory",
                       "--input", image, "--scanners", "vuln", "--offline-scan", "--skip-db-update",
                       "--skip-java-db-update", "--disable-telemetry", "--skip-version-check",
                       "--parallel", "2", "--format", "json", "--no-progress"]
    if command is None or scanner.endswith("-image") and not subject:
        return {**provenance, "status": "unavailable", "reason": "scope"}
    if scanner == "hadolint":
        target = spec["root"]
        if not target or target == ".":
            return {**provenance, "status": "unavailable", "reason": "scope"}
        command = [*command, "/workspace/" + target]
    root = "/workspace" if scanner == "gosec" else "/tmp"
    env = [entry for key, value in ENV.items() for entry in ("-e", key + "=" + value)]
    prefix = ["exec", "--workdir", root, *env, name]
    try:
        if tool == "semgrep":
            version_command = ["/usr/local/bin/python", "-c",
                               "import importlib.metadata; print(importlib.metadata.version('semgrep'))"]
        else:
            version_command = [f"/usr/local/bin/{command[0]}", *VERSION.get(tool, ["--version"])]
        raw_version = run([*prefix, *version_command], 12_000, min(deadline, time.monotonic() + 12))
        version, database = _metadata(tool, raw_version)
        if tool == "gosec" and not version:
            version = run([*prefix, "/bin/cat", "/opt/devsecops/gosec-version"], 200, deadline).decode().strip()
        ruleset = f"builtin-{version}"
        if scanner in FIXED_RULES:
            config = run([*prefix, "/bin/cat", FIXED_RULES[scanner]], 40_000, deadline)
            ruleset = "sha256:" + hashlib.sha256(config).hexdigest()
        provenance.update(version=version, ruleset=ruleset)
        if tool == "grype":
            details = run([*prefix, "/usr/local/bin/grype", "db", "status", "-o", "json"], 15_000, deadline)
            database = json.loads(details).get("built")
        if tool in {"grype", "trivy"}:
            if not database:
                return {**provenance, "status": "unavailable", "reason": "database"}
            provenance["database_updated_at"] = database
        if tool == "trivy":
            # Trivy opens an advisory database for writing. Use a bounded per-job copy of the public cache.
            prepared = [
                "/bin/sh", "-ec", 'test "$(stat -c %s /scanner-db/trivy/db/trivy.db)" -le 2500000000; '
                'mkdir -p /scanner-cache/db; cp --sparse=always /scanner-db/trivy/db/trivy.db /scanner-cache/db/; '
                'cp /scanner-db/trivy/db/metadata.json /scanner-cache/db/',
            ]
            run([*prefix, *prepared], 200, deadline)
        output = run([*prefix, f"/usr/local/bin/{command[0]}", *command[1:]], MAX_REPORT, deadline)
        if scanner == "gitleaks":
            output = run([*prefix, "/bin/cat", "/tmp/report.json"], MAX_REPORT, deadline)
        return {**provenance, "status": "completed", "report": output.decode()}
    except TimeoutError:
        return {**provenance, "status": "failed", "reason": "timeout"}
    except (OSError, ValueError, AttributeError, UnicodeError):
        reason = "database" if tool in {"trivy", "grype"} and "database_updated_at" not in provenance else "command"
        return {**provenance, "status": "unavailable" if reason == "database" else "failed", "reason": reason}
