"""Host-side, outbound-only execution worker for an operator-controlled Docker daemon."""

import argparse
import base64
import getpass
import hashlib
import io
import json
import os
import queue
import re
import shlex
import socket
import ssl
import subprocess
import sys
import tarfile
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path, PurePosixPath
from threading import Event, Thread
from urllib.error import HTTPError, URLError
from urllib.request import HTTPSHandler, ProxyHandler, Request, build_opener
from uuid import uuid4

if os.name == "nt":
    import msvcrt
else:
    import fcntl

from reports import parse
from scan_subjects import approved_har, approved_image
from scanners import perform

IMAGE = {
    "node": "node:22-bookworm-slim", "python": "python:3.12-slim-bookworm",
    "maven": "maven:3.9-eclipse-temurin-21", "gradle": "gradle:8-jdk21",
    "go": "golang:1.24-bookworm", "static": "debian:bookworm-slim",
}
MAX_SOURCE = 96 * 1024 * 1024
MAX_OUTPUT = 1_850_000
MAX_ARTIFACT_EXPANDED = 8 * 1024 * 1024
MAX_RESPONSE = 34 * 1024 * 1024
CONTROL = re.compile(r"[\x00-\x08\x0b-\x1f\x7f-\x9f\u202a-\u202e\u2066-\u2069]")
PROTECTED = {".git", ".aws", ".ssh", ".npmrc", ".netrc", ".pypirc", "credentials", "id_rsa", "id_ed25519"}
ENV_SAMPLES = {".env.example", ".env.template", ".env.sample"}


class BrokerError(Exception):
    def __init__(self, status):
        self.status = status


class Broker:
    def __init__(self, url: str, certificate: str, identity: str, profile: str, bootstrap: str):
        from urllib.parse import urlsplit
        parsed = urlsplit(url)
        if parsed.scheme != "https" or not parsed.hostname or parsed.path not in {"", "/"} or parsed.username or (
            parsed.password or parsed.query or parsed.fragment
        ):
            raise ValueError("The broker URL must be a trusted HTTPS origin.")
        self.root = url.rstrip("/") + "/worker/v1"
        self.transport = build_opener(ProxyHandler({}), HTTPSHandler(context=ssl.create_default_context(
            cafile=certificate or None,
        )))
        self.worker = self.request("register", {"profile": profile, "identity": identity},
                                   headers={"X-Service-Token": bootstrap})

    def request(self, path: str, data: dict, *, headers=None, timeout=12):
        request = Request(self.root + "/" + path, method="POST", data=json.dumps(data).encode(),
                          headers={"Content-Type": "application/json", **(headers or {})})
        try:
            with self.transport.open(request, timeout=timeout) as response:
                raw = response.read(MAX_RESPONSE + 1)
                if len(raw) > MAX_RESPONSE:
                    raise BrokerError(413)
                return json.loads(raw)
        except HTTPError as exc:
            exc.close()
            raise BrokerError(exc.code) from None
        except (URLError, OSError, ValueError) as exc:
            raise BrokerError(503) from exc

    def invoke(self, path: str, data: dict, *, timeout=12):
        return self.request(path, data, timeout=timeout,
                            headers={"Authorization": "Bearer " + self.worker["credential"]})


def safe_path(value: str, *, directory=False) -> PurePosixPath:
    if value.startswith(("/", "-")) or "\\" in value or len(value) > 480 or CONTROL.search(value):
        raise ValueError("Unsafe relative path")
    parts = value.rstrip("/").split("/") if directory else value.split("/")
    if len(parts) > 32 or any(part in {"", ".", ".."} or part.startswith("-") for part in parts):
        raise ValueError("Unsafe archive path")
    return PurePosixPath(*parts)


SCANNER_CONFIGS = {".semgrepignore", ".gitleaks.toml", ".gitleaksignore", ".trivyignore",
                   ".trivyignore.yaml", ".hadolint.yaml", ".hadolint.yml", ".bandit"}


def allowed(path: PurePosixPath, *, scanner: bool = False) -> bool:
    if scanner:
        return not any(part.lower() in (SCANNER_CONFIGS | {".git", ".aws", ".ssh"}) for part in path.parts)
    return not any(part.lower() in PROTECTED or (
        part.lower().startswith(".env") and part.lower() not in ENV_SAMPLES
    ) or part.lower().endswith((".pem", ".key", ".p12", ".jks")) for part in path.parts)


def sanitize_archive(raw: bytes, *, source: bool, scanner: bool = False) -> bytes:
    incoming = io.BytesIO(raw)
    output = io.BytesIO()
    total = 0
    prefix = None
    max_bytes = MAX_SOURCE if source else MAX_ARTIFACT_EXPANDED
    with tarfile.open(fileobj=incoming, mode="r:*") as given, tarfile.open(fileobj=output, mode="w:gz") as cleaned:
        for index, item in enumerate(given):
            if index >= (8000 if source else 4000):
                raise ValueError("Archive has too many entries")
            filename = item.name.removeprefix("./")
            if filename in {"", "."} and item.isdir():
                continue
            path = safe_path(filename, directory=item.isdir())
            if source:
                prefix = prefix or path.parts[0]
                if path.parts[0] != prefix:
                    raise ValueError("The provider archive has no single snapshot root")
                if len(path.parts) == 1:
                    if item.isdir():
                        continue
                    raise ValueError("The provider archive has an invalid root")
                path = PurePosixPath(*path.parts[1:])
            if not allowed(path, scanner=scanner) or not (item.isfile() or item.isdir()):
                continue
            total += item.size
            if total > max_bytes:
                raise ValueError("Expanded archive exceeds the size limit")
            entry = tarfile.TarInfo(str(path))
            entry.type = tarfile.DIRTYPE if item.isdir() else tarfile.REGTYPE
            entry.mode = 0o755 if item.isdir() or item.mode & 0o100 else 0o644
            entry.size = item.size if item.isfile() else 0
            cleaned.addfile(entry, given.extractfile(item) if item.isfile() else None)
    if len(output.getbuffer()) > (MAX_SOURCE if source else MAX_OUTPUT):
        raise ValueError("Packaged archive exceeds the size limit")
    return output.getvalue()


def docker(*args: str, data: bytes | None = None, timeout: int = 20) -> bytes:
    return subprocess.run(["docker", *args], input=data, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                          timeout=timeout, check=True).stdout


def upload(filename: str, kind: str, data: bytes) -> dict:
    return {"filename": filename, "kind": kind, "data": base64.b64encode(data).decode()}


def _pump_pipe(stream, chunks: queue.Queue[bytes], size: int) -> None:
    try:
        fd = stream.fileno()
        while True:
            chunk = os.read(fd, size)
            chunks.put(chunk)
            if not chunk:
                break
    except OSError:
        chunks.put(b"")


def bounded_command(args: list[str], limit: int, deadline: float) -> bytes:
    with subprocess.Popen(["docker", *args], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL) as child:
        output = bytearray()
        chunks: queue.Queue[bytes] = queue.Queue()
        Thread(target=_pump_pipe, args=(child.stdout, chunks, 65_536), daemon=True).start()
        try:
            while time.monotonic() < deadline:
                try:
                    chunk = chunks.get(timeout=max(0.01, deadline - time.monotonic()))
                except queue.Empty:
                    break
                if not chunk:
                    if child.wait(max(.01, deadline - time.monotonic())) == 0:
                        return bytes(output)
                    raise ValueError("Output command failed")
                output.extend(chunk)
                if len(output) > limit:
                    raise ValueError("Output exceeded collection limits")
            raise TimeoutError("Output collection timed out")
        finally:
            if child.poll() is None:
                child.kill()


def log_process(command: list[str], script: bytes, broker: Broker, lease: dict, cancel: Event,
                deadline: float, private: bool, offset: int) -> tuple[int | None, str, int]:
    saved = bytearray()
    lines = []
    with subprocess.Popen(["docker", *command], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                          stderr=subprocess.STDOUT) as child:
        try:
            child.stdin.write(script)
            child.stdin.close()
            buffer = bytearray()
            chunks: queue.Queue[bytes] = queue.Queue()
            Thread(target=_pump_pipe, args=(child.stdout, chunks, 16_384), daemon=True).start()
            ended = False
            while not ended and not cancel.is_set() and time.monotonic() < deadline:
                try:
                    chunk = chunks.get(timeout=.25)
                except queue.Empty:
                    continue
                if not chunk:
                    ended = True
                if len(saved) < 325_000:
                    saved.extend(chunk[:325_000 - len(saved)])
                if not private and offset < 600:
                    buffer.extend(chunk)
                    while b"\n" in buffer or len(buffer) > 4000 or ended and buffer:
                        line, count, remaining = buffer.partition(b"\n")
                        if len(line) > 4000:
                            line, remaining = line[:4000], line[4000:] + count + remaining
                        buffer = bytearray(remaining)
                        value = CONTROL.sub("", line.decode(errors="replace").rstrip("\r"))
                        lines.append({"level": "error" if re.search(r"\berror\b|\bfailed\b", value, re.I)
                                      else "info", "text": value})
                        if len(lines) >= 20:
                            break
                    if lines:
                        try:
                            result = broker.invoke("logs", {**lease, "offset": offset, "lines": lines}, timeout=4)
                        except BrokerError as exc:
                            if exc.status in {401, 403, 404, 409}:
                                cancel.set()
                        else:
                            offset = result["offset"]
                        lines.clear()
            if not ended:
                return None, "", offset
            return child.wait(timeout=2), saved.decode(errors="replace"), offset
        finally:
            if child.poll() is None:
                child.kill()


def run_commands(name: str, stage: dict, variables: dict, broker: Broker, lease: dict, cancel: Event,
                 deadline: float) -> tuple[int | None, str]:
    root = stage["root"]
    if root != ".":
        safe_path(root, directory=True)
    builtins = {"HOME": "/tmp/run", "TMPDIR": "/tmp", "XDG_CACHE_HOME": "/tmp/cache",
                "GOCACHE": "/tmp/go-cache", "GOPATH": "/tmp/go", "GOTOOLCHAIN": "local",
                "GOMAXPROCS": "2", "GOFLAGS": "-p=2",
                "NPM_CONFIG_CACHE": "/tmp/npm", "PIP_NO_INPUT": "1", "PIP_CACHE_DIR": "/tmp/pip",
                "GRADLE_USER_HOME": "/tmp/gradle", "PYTHONDONTWRITEBYTECODE": "1"}
    base = ["/bin/mkdir -p /tmp/run", "umask 077"]
    for key, value in {**builtins, **variables}.items():
        if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]{0,127}", key) or "\0" in value:
            raise ValueError("Invalid execution variable")
        base.append(f"export {key}={shlex.quote(value)}")
    base.append(f"cd -- {shlex.quote('/workspace/' + root)}")
    output = []
    offset = 0
    for command in stage["commands"]:
        if cancel.is_set() or time.monotonic() >= deadline:
            return None, ""
        # Pass scripts through stdin. The host process arguments never contain user commands or values.
        script = ("set -eu\n" + "\n".join([*base, command, ""])).encode()
        code, captured, offset = log_process(["exec", "-i", name, "/bin/sh", "-s"], script, broker,
                                             lease, cancel, deadline, bool(variables), offset)
        output.append(captured)
        if code != 0:
            return code, captured
    return 0, output[-1] if output else ""


def junit_report(name: str, root: str, deadline: float) -> bytes | None:
    base = "/workspace/" + root + "/"
    candidates = [".devsecops-junit.xml", "junit.xml", "test-results.xml"]
    try:
        files = bounded_command(["exec", name, "/usr/bin/find", base, "-maxdepth", "6", "-type", "f",
                                 "-name", "TEST-*.xml", "-print"], 20_000, min(deadline, time.monotonic() + 4))
        candidates.extend(path.removeprefix(base) for path in files.decode().splitlines()[:8] if path.startswith(base))
    except (ValueError, UnicodeError, TimeoutError):
        pass
    combined = []
    from xml.etree import ElementTree
    for candidate in candidates:
        safe_path(candidate)
        try:
            raw = bounded_command(["exec", name, "/bin/cat", base + candidate], 200_000,
                                  min(deadline, time.monotonic() + 4))
            if b"<!DOCTYPE" in raw.upper() or b"<!ENTITY" in raw.upper():
                continue
            combined.append(ElementTree.fromstring(raw))
        except (ValueError, TimeoutError, ElementTree.ParseError):
            continue
    if not combined:
        return None
    suite = ElementTree.Element("testsuites")
    suite.extend(combined)
    return ElementTree.tostring(suite)


def execute(broker: Broker, job: dict, profile: str, manifest: dict) -> None:
    lease = {key: job[key] for key in ("worker_id", "attempt_id", "token")}
    stage = job["stage"]
    name = "devsecops-job-" + uuid4().hex
    ended, cancelled = Event(), Event()
    last = time.monotonic()
    deadline = last + stage["timeout_seconds"]
    watchdog = None

    def renew():
        nonlocal last
        allowance = 25
        while not ended.wait(3):
            try:
                response = broker.invoke("heartbeat", lease, timeout=4)
            except BrokerError as exc:
                if exc.status in {401, 403, 404, 409} or time.monotonic() - last >= allowance:
                    cancelled.set()
                    return
            else:
                last = time.monotonic()
                allowance = min(25, response["lease_seconds"] - 8)
                guard = watchdog
                if guard and guard.stdin:
                    try:
                        guard.stdin.write(b".")
                        guard.stdin.flush()
                    except OSError:
                        if not ended.is_set():
                            cancelled.set()
                        return

    thread = Thread(target=renew, daemon=True)
    thread.start()
    outcome = {"outcome": "failed", "failure": "runner"}
    created = False
    try:
        adapter = stage["adapter"]
        scan_subject = None
        image_scan = adapter == "scan" and stage["scanner"].endswith("-image")
        passive = adapter == "scan" and stage["scanner"] == "zap"
        if image_scan or passive:
            scan_subject = approved_har(job["source"]) if passive else approved_image(job["source"])
            if not scan_subject:
                outcome = {"outcome": "failed", "scan": {
                    "scanner": stage["scanner"], "status": "unavailable", "reason": "scope",
                }}
                return
        if adapter in {"checkout", "build", "test", "scan"} and not (image_scan or passive):
            outcome["failure"] = "archive"
            result = broker.invoke("source", lease, timeout=min(58, max(3, stage["timeout_seconds"])))
            raw = base64.b64decode(result["archive"], validate=True)
            if profile == "trusted-fixture":
                source = job["source"]
                fixture = manifest.get(source["external_repository_id"], {})
                commit = source["commit_sha"]
                expected = fixture.get("sha256") if fixture.get("sha") == commit else None
                if source.get("remediation_approval") and fixture.get("sha") == source.get("remediation_base"):
                    expected = fixture.get("remediation_commits", {}).get(commit)
                if expected != hashlib.sha256(raw).hexdigest():
                    raise ValueError("Fixture provenance failed")
                if adapter in {"build", "test"}:
                    roots = {"frontend": "node", "backend": "python"} if source["external_repository_id"] == "multi" else {
                        ".": next(iter(fixture["commands"])),
                    }
                    if source["external_repository_id"] == "security":
                        roots = {".": "python"}
                    if roots.get(stage["root"]) != stage["runtime"] or not set(stage["commands"]).issubset(
                        fixture["commands"].get(stage["runtime"], []),
                    ) or (stage["variables"] and (
                        stage["adapter"] != "test" or stage["runtime"] != "python"
                        or stage["variables"] != ["PHASE3_TEST_MARKER"]
                    )):
                        raise ValueError("Fixture profile only accepts bundled commands")
            snapshot = sanitize_archive(raw, source=True, scanner=adapter == "scan")
        if adapter == "checkout":
            outcome = {"outcome": "succeeded"}
        elif adapter == "package":
            outcome = {"outcome": "succeeded"}
        elif adapter in {"build", "test", "scan"}:
            if cancelled.is_set() or time.monotonic() >= deadline:
                raise TimeoutError("Lease or deadline elapsed")
            outcome["failure"] = "setup"
            limits = stage["resources"]
            configured_image = stage.get("runtime_image") or IMAGE[stage["runtime"]]
            image_key = "DEVSECOPS_IMAGE_" + re.sub(r"[^A-Z0-9]", "_", configured_image.upper())
            image = os.environ.get(image_key, configured_image)
            workspace_flags = "rw,noexec" if adapter == "scan" else "rw,exec"
            if adapter == "scan":
                image = (os.environ.get("DEVSECOPS_ZAP_IMAGE", "ghcr.io/zaproxy/zaproxy:2.17.0") if passive
                         else os.environ.get("DEVSECOPS_SCANNER_IMAGE", "devsecops-scanners:phase4"))
                outcome["scan"] = {"scanner": stage["scanner"], "status": "unavailable", "reason": "runtime"}
            image_id = docker("image", "inspect", "--format", "{{.Id}}", image).decode().strip()
            if not re.fullmatch(r"sha256:[0-9a-f]{64}", image_id):
                raise ValueError("The approved local runtime image is unavailable")
            watchdog = subprocess.Popen([sys.executable, str(Path(__file__).with_name("watchdog.py")), name],
                                        stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                        start_new_session=True)
            cache_mount = ["--mount", "type=volume,source=devsecops-security-db,target=/scanner-db,readonly"] if (
                adapter == "scan" and stage["scanner"].removesuffix("-image") in {"trivy", "grype"}
            ) else []
            if adapter == "scan" and stage["scanner"].removesuffix("-image") == "trivy":
                cache_mount += ["--mount", "type=volume,destination=/scanner-cache"]
            temporary_mb = 512 if passive else 128
            if adapter in {"build", "test"} and stage["runtime"] == "go":
                temporary_mb = max(temporary_mb, min(limits["storage_mb"], 512))
            docker("run", "-d", "--rm", "--pull=never", "--name", name,
                   "--label", "io.devsecops.temporary=true", "--label", "io.devsecops.attempt=" + job["attempt_id"],
                   "--runtime", "runsc" if profile == "gvisor" else "runc",
                   "--network", "none", "--read-only", "--user", "65532:65532",
                   "--cap-drop", "ALL", "--security-opt", "no-new-privileges=true",
                   "--cpus", str(limits["cpus"]), "--memory", f"{limits['memory_mb']}m",
                   "--memory-swap", f"{limits['memory_mb']}m", "--pids-limit", str(limits["processes"]),
                   "--ulimit", "nofile=1024:1024", "--ulimit", "core=0:0",
                   "--tmpfs", f"/workspace:{workspace_flags},nosuid,nodev,uid=65532,gid=65532,size={limits['storage_mb']}m",
                   "--tmpfs", f"/tmp:rw,exec,nosuid,nodev,uid=65532,gid=65532,size={temporary_mb}m",
                   *cache_mount, "--log-driver", "none", "--entrypoint", "/bin/sleep",
                   image_id, str(stage["timeout_seconds"] + 45))
            created = True
            if scan_subject:
                blob, kind, digest = scan_subject
                target = "/workspace/.devsecops-passive.har" if passive else "/workspace/.devsecops-approved-image.tar"
                docker("exec", "-i", name, "/bin/sh", "-c", "umask 077; cat > " + target,
                       data=blob, timeout=max(1, int(deadline - time.monotonic())))
                if passive:
                    helper = Path(__file__).with_name("passive_zap.py").read_bytes()
                    docker("exec", "-i", name, "/bin/sh", "-c", "umask 077; cat > /tmp/passive_zap.py", data=helper)
            else:
                docker("exec", "-i", name, "/bin/tar", "-xzf", "-", "-C", "/workspace", data=snapshot,
                       timeout=max(1, int(deadline - time.monotonic())))
            if adapter == "scan":
                if cancelled.is_set() or time.monotonic() >= deadline:
                    raise TimeoutError("Lease or deadline elapsed")
                if passive:
                    candidate = {"scanner": "zap", "image_digest": image_id, "subject_digest": digest,
                                 "ruleset": image_id}
                    try:
                        raw = bounded_command(["exec", name, "python3", "/tmp/passive_zap.py"], 1_550_000, deadline)
                        scan = json.loads(raw)
                        scanned = {**candidate, "status": "completed", "version": scan["version"],
                                   "report": json.dumps(scan["report"])}
                    except TimeoutError:
                        scanned = {**candidate, "status": "failed", "reason": "timeout"}
                    except (ValueError, KeyError):
                        scanned = {**candidate, "status": "failed", "reason": "command"}
                else:
                    scanned = perform(name, stage, image_id, bounded_command, deadline,
                                      subject=(kind, digest) if scan_subject else None)
                outcome = {"outcome": "succeeded" if scanned["status"] == "completed" else "failed", "scan": scanned}
            else:
                outcome["failure"] = "variables"
                response = broker.invoke("variables", lease) if stage["variables"] else {"variables": {}}
                variables = response["variables"]
                if profile == "trusted-fixture" and variables and variables != {"PHASE3_TEST_MARKER": "fixture-marker"}:
                    raise ValueError("The fixture only accepts its synthetic marker")
                if cancelled.is_set() or time.monotonic() >= deadline:
                    raise TimeoutError("Lease or deadline elapsed")
                outcome["failure"] = "runner"
                code, output = run_commands(name, stage, variables, broker, lease, cancelled, deadline)
                if code is None:
                    raise TimeoutError("The execution was interrupted")
                outcome = {"outcome": "succeeded" if code == 0 else "failed",
                           **({"failure": "exit_code", "exit_code": min(255, max(0, code))} if code else {})}
                if adapter == "test":
                    xml = junit_report(name, stage["root"], deadline) if stage["report_format"] == "junit" else None
                    parsed = parse(output, stage.get("report_format") or "", xml)
                    if parsed:
                        if variables:
                            parsed["details"] = []
                        outcome["tests"] = parsed
                        if parsed["failed"] and code == 0:
                            outcome.update(outcome="failed", failure="tests")
                        if not variables:
                            data = json.dumps(parsed, ensure_ascii=True).encode()
                            outcome["artifacts"] = [upload("test-results.json", "test_report", data)]
                if adapter == "build" and code == 0 and stage["output"] and not variables:
                    outcome["failure"] = "artifact"
                    base = "/workspace/" + stage["root"]
                    output_path = stage["output"]
                    if output_path == ".":
                        raise ValueError("Artifact collection requires a dedicated output path")
                    safe_path(output_path)
                    raw = bounded_command(["exec", name, "/bin/tar", "-czf", "-", "-C", base, "--", output_path],
                                          MAX_OUTPUT, deadline)
                    cleaned = sanitize_archive(raw, source=False)
                    outcome = {"outcome": "succeeded", "artifacts": [upload("build-output.tar.gz", "build_output", cleaned)]}
    except BrokerError as exc:
        if exc.status in {401, 403, 404, 409} and not cancelled.is_set():
            outcome["outcome"] = "blocked"
    except (TimeoutError, subprocess.TimeoutExpired):
        outcome = {"outcome": "timed_out", "failure": "timeout"}
    except (ValueError, OSError, subprocess.CalledProcessError, tarfile.TarError, KeyError):
        outcome["outcome"] = "blocked" if outcome.get("failure") == "variables" else "failed"
    finally:
        if created:
            try:
                docker("rm", "-fv", name, timeout=10)
            except (OSError, subprocess.SubprocessError):
                pass
        if not cancelled.is_set():
            try:
                broker.invoke("finish", {**lease, **outcome}, timeout=12)
            except BrokerError as exc:
                print(f"Attempt finish was unavailable ({exc.status}). Its lease will be reconciled.", flush=True)
        ended.set()
        thread.join(timeout=5)
        if watchdog and watchdog.stdin:
            watchdog.stdin.close()
            try:
                watchdog.wait(timeout=11)
            except subprocess.TimeoutExpired:
                pass


def _acquire_worker_lock() -> int:
    if os.name == "nt":
        user = re.sub(r"[^a-zA-Z0-9_.-]", "_", getpass.getuser())
        lock_path = Path(tempfile.gettempdir()) / f"devsecops-worker-{user}.lock"
        if lock_path.is_symlink():
            raise OSError("Refusing symlink worker lock file")
        handle = os.open(lock_path, os.O_CREAT | os.O_RDWR, 0o600)
        os.lseek(handle, 0, os.SEEK_SET)
        msvcrt.locking(handle, msvcrt.LK_NBLCK, 1)
        return handle
    lock_path = Path(os.getenv("XDG_RUNTIME_DIR", "/tmp")) / f"devsecops-worker-{os.getuid()}.lock"
    handle = os.open(lock_path, os.O_CREAT | os.O_NOFOLLOW | os.O_RDWR, 0o600)
    fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
    return handle


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--profile", choices=["trusted-fixture", "gvisor"], required=True)
    parser.add_argument("--url", default="https://localhost:8443")
    parser.add_argument("--ca", default="")
    parser.add_argument("--catalog", type=Path)
    parser.add_argument("--unlink-catalog", action="store_true")
    parser.add_argument("--parallel", type=int, choices=range(1, 9), default=3)
    args = parser.parse_args()
    if args.profile == "gvisor" and "runsc" not in json.loads(docker("info", "--format", "{{json .Runtimes}}")):
        parser.error("The approved gVisor runtime named runsc is required. No ordinary Docker fallback is available.")
    if args.profile == "trusted-fixture" and not args.catalog:
        parser.error("The fixture profile needs a locally generated synthetic catalog manifest.")
    manifest = json.loads(args.catalog.read_bytes()) if args.catalog else {}
    if args.catalog and args.unlink_catalog:
        args.catalog.unlink(missing_ok=True)
    enrollment = os.environ.pop("DEVSECOPS_WORKER_ENROLLMENT", "")
    if len(enrollment) < 32:
        parser.error("Set DEVSECOPS_WORKER_ENROLLMENT from the trusted runner configuration.")
    _lock_handle = _acquire_worker_lock()
    identity = re.sub(r"[^a-zA-Z0-9_.-]", "-", socket.gethostname())[:60] + "-phase3"
    broker = Broker(args.url, args.ca, identity, args.profile, enrollment)
    print(f"Worker registered for {args.profile} with {args.parallel} execution slots.", flush=True)
    tasks = set()
    # Fixed concurrency and bounded polling. Job state is always stored in PostgreSQL.
    with ThreadPoolExecutor(max_workers=args.parallel) as pool:
        while True:
            finished = {task for task in tasks if task.done()}
            for task in finished:
                if task.exception():
                    print("An unexpected worker error occurred. The attempt lease will be reconciled.", flush=True)
            tasks.difference_update(finished)
            if len(tasks) >= args.parallel:
                time.sleep(.3)
                continue
            try:
                response = broker.invoke(broker.worker["worker_id"] + "/claim", {})
            except BrokerError as exc:
                if exc.status == 401 and not tasks:
                    broker = Broker(args.url, args.ca, identity, args.profile, enrollment)
                time.sleep(2)
                continue
            job = response["job"]
            if job:
                tasks.add(pool.submit(execute, broker, job, args.profile, manifest))
            else:
                time.sleep(.65)


if __name__ == "__main__":
    main()
