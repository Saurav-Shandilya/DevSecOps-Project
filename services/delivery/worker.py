#!/usr/bin/env python3
"""Private, enrolled Docker delivery worker. The broker is its only control plane."""

import argparse
import hashlib
import http.client
import ipaddress
import json
import os
import re
import socket
import ssl
import subprocess
import tarfile
import tempfile
import time
from io import BytesIO
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import HTTPSHandler, HTTPRedirectHandler, ProxyHandler, Request, build_opener
from uuid import UUID

if os.name == "nt":
    import msvcrt
else:
    import fcntl

ARCHIVE_LIMIT = 128 * 1024 * 1024
DIGEST = re.compile(r"sha256:[a-f0-9]{64}")
KEY = re.compile(r"[a-z][a-z0-9-]{0,30}")
ENV_KEY = re.compile(r"[A-Z][A-Z0-9_]{0,79}")
DOCKER = ("docker",) if os.name == "nt" else ("/usr/bin/docker", "--host", "unix:///var/run/docker.sock")
MANAGED = "io.devsecops.delivery.target"
ATTEMPT = "io.devsecops.delivery.deployment"
PROVIDER = "io.devsecops.delivery.provider"


class DeliveryError(Exception):
    pass


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


class Broker:
    def __init__(self, origin, ca, token):
        url = urlsplit(origin)
        if url.scheme != "https" or not url.hostname or url.username or url.password or url.path not in {"", "/"} \
                or url.query or url.fragment:
            raise ValueError("Expected an HTTPS platform origin.")
        self.origin = origin.rstrip("/")
        self.token = token
        self.opener = build_opener(ProxyHandler({}), NoRedirect(),
                                   HTTPSHandler(context=ssl.create_default_context(cafile=ca)))

    def post(self, endpoint, body):
        request = Request(self.origin + "/delivery-worker/v1/" + endpoint,
                          json.dumps(body).encode(), {"Content-Type": "application/json", "X-Service-Token": self.token})
        with self.opener.open(request, timeout=60) as response:
            return json.load(response) if response.status != 204 else None


def docker(*args, data=None, allow_missing=False, timeout=15):
    if os.name == "nt":
        env = {
            "PATH": os.environ.get("PATH", ""),
            "SystemRoot": os.environ.get("SystemRoot", r"C:\Windows"),
            "USERPROFILE": str(Path.home()),
        }
    else:
        env = {"PATH": "/usr/local/bin:/usr/bin:/bin", "HOME": str(Path.home())}
    result = subprocess.run([*DOCKER, *args], input=data, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                            timeout=timeout, check=False, cwd=tempfile.gettempdir(), env=env)
    if result.returncode:
        if allow_missing and (b"No such container:" in result.stderr or (
            b"network " in result.stderr and result.stderr.rstrip().endswith(b" not found")
        )):
            return None
        raise DeliveryError("rollout_failed")
    return result.stdout


def sha(data):
    return "sha256:" + hashlib.sha256(data).hexdigest()


def read_bounded(path, limit):
    if path.is_symlink():
        raise ValueError("Refusing symlinked delivery artifact.")
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0)
    with os.fdopen(os.open(path, flags), "rb") as stream:
        value = stream.read(limit + 1)
    if not value or len(value) > limit:
        raise ValueError("Invalid admitted item length.")
    return value


def admitted_archive(root, binding):
    org, project = (str(UUID(binding[key])) for key in ("organization_id", "project_id"))
    digest, commit = binding["image_archive_digest"], binding["commit_sha"]
    if not DIGEST.fullmatch(digest) or not re.fullmatch(r"[0-9a-f]{40,64}", commit):
        raise DeliveryError("image_mismatch")
    try:
        descriptor = json.loads(read_bounded(root / org / project / (commit + ".json"), 8192))
        if descriptor["commit_sha"] != commit or descriptor["sha256"] != digest[7:] or (
            descriptor["format"] != "docker-archive"
        ):
            raise ValueError("Unqualified image descriptor.")
        archive = read_bounded(root / "blobs" / (digest[7:] + ".tar"), ARCHIVE_LIMIT)
    except (OSError, ValueError, KeyError, TypeError) as exc:
        raise DeliveryError("image_unavailable") from exc
    if sha(archive) != digest:
        raise DeliveryError("image_mismatch")
    try:
        with tarfile.open(fileobj=BytesIO(archive), mode="r:") as tar:
            manifest = tar.extractfile("manifest.json")
            records = json.loads(manifest.read(16_385))
            if len(records) != 1 or records[0]["RepoTags"] != ["devsecops-delivery-fixture:" + commit] or (
                len(records[0]["Layers"]) != 1
            ):
                raise ValueError("Expected exactly one image.")
            config = tar.extractfile(records[0]["Config"]).read(1_048_577)
            metadata = json.loads(config)["config"]
            if len(config) > 1_048_576 or metadata.get("Volumes") or metadata.get("Entrypoint") != ["/server"] or (
                metadata.get("Labels", {}).get("org.opencontainers.image.revision") != commit
            ):
                raise ValueError("Image configuration is outside the enrolled profile.")
            with tarfile.open(fileobj=tar.extractfile(records[0]["Layers"][0]), mode="r:*") as filesystem:
                app = filesystem.extractfile("server").read(8 * 1024 * 1024 + 1)
                if sha(app) != binding["application_digest"]:
                    raise ValueError("The image does not contain the verified build output.")
    except (OSError, AttributeError, ValueError, KeyError, TypeError, tarfile.TarError) as exc:
        raise DeliveryError("image_mismatch") from exc
    return archive, sha(config)


def env_file(path, service, values):
    entries = [f'PORT={service["port"]}']
    for name in service["variables"]:
        value = values.get(name)
        if not ENV_KEY.fullmatch(name) or name == "PORT" or not isinstance(value, str) or any(
            character in value for character in ("\n", "\r", "\x00")
        ):
            raise DeliveryError("worker_error")
        entries.append(f"{name}={value}")
    with path.open("x", opener=lambda filename, flags: os.open(filename, flags, 0o600)) as file:
        file.write("\n".join(entries) + "\n")


def inspect_container(name, network):
    fmt = '{{json .Image}} {{json .State.Running}} {{json .Config.Labels}} {{json .NetworkSettings.Networks}}'
    raw = docker("container", "inspect", "--format", fmt, name, allow_missing=True)
    if raw is None:
        return None
    decoder = json.JSONDecoder()
    values = []
    tail = raw.decode()
    for _ in range(4):
        value, length = decoder.raw_decode(tail.lstrip())
        values.append(value)
        tail = tail.lstrip()[length:]
    image, running, labels, networks = values
    return image, running, labels or {}, (networks or {}).get(network, {}).get("IPAddress")


def verify_containers(names, network, expected, target, attempt, provider):
    destinations = {}
    for service, name in names.items():
        details = inspect_container(name, network)
        if not details:
            raise DeliveryError("rollout_failed")
        image_id, running, labels, address = details
        if image_id != expected or not running or labels.get(MANAGED) != target or labels.get(ATTEMPT) != attempt \
                or labels.get(PROVIDER) != provider:
            raise DeliveryError("image_mismatch")
        if not address or not ipaddress.IPv4Address(address).is_private:
            raise DeliveryError("target_unavailable")
        destinations[service] = address
    return destinations


def activate_network(network, target):
    expected = {"driver": "bridge", "internal": True, "labels": {MANAGED: target}}
    fmt = '{"driver": {{json .Driver}}, "internal": {{json .Internal}}, "labels": {{json .Labels}}}'
    data = docker("network", "inspect", "--format", fmt, network, allow_missing=True)
    if data is None:
        docker("network", "create", "--driver", "bridge", "--internal", "--label", f"{MANAGED}={target}", network)
    elif json.loads(data) != expected:
        raise DeliveryError("target_unavailable")


def services_for(configuration, namespace):
    names = {}
    for service in configuration["services"]:
        if not KEY.fullmatch(service["name"]):
            raise DeliveryError("worker_error")
        names[service["name"]] = namespace + "-" + service["name"]
    if not names or len(names) != len(configuration["services"]):
        raise DeliveryError("worker_error")
    return names


def replace_single(service, name, network, image, labels, env):
    existing = inspect_container(name, network)
    if existing:
        if existing[2].get(MANAGED) != labels[MANAGED] or existing[2].get(PROVIDER) != "docker":
            raise DeliveryError("target_unavailable")
        docker("container", "rm", "--force", name)
    docker("run", "--detach", "--name", name, "--pull", "never", "--network", network,
           "--security-opt", "no-new-privileges=true", "--cap-drop", "ALL", "--user", "65534:65534", "--read-only",
           "--memory", f'{service["memory_mb"]}m', "--cpus", str(service["cpu_millis"] / 1000), "--pids-limit", "64",
           "--log-driver", "none", "--restart", "no", "--env-file", str(env),
           *(arg for key, value in labels.items() for arg in ("--label", f"{key}={value}")), image)


def replace_compose(configuration, namespace, names, network, image, labels, folder):
    services = {
        service["name"]: {
            "image": image, "container_name": names[service["name"]], "user": "65534:65534",
            "read_only": True, "security_opt": ["no-new-privileges:true"], "cap_drop": ["ALL"],
            "pids_limit": 64, "mem_limit": f'{service["memory_mb"]}m', "cpus": service["cpu_millis"] / 1000,
            "logging": {"driver": "none"}, "labels": labels, "restart": "no",
            "env_file": [{"path": str(folder / (service["name"] + ".vars")), "format": "raw"}],
        } for service in configuration["services"]
    }
    for container in names.values():
        existing = inspect_container(container, network)
        if existing and (existing[2].get(MANAGED) != labels[MANAGED] or existing[2].get(PROVIDER) != "compose"
                         or existing[2].get("com.docker.compose.project") != namespace):
            raise DeliveryError("target_unavailable")
    config = {"services": services, "networks": {"default": {"name": network, "external": True}}}
    docker("compose", "--project-name", namespace, "--project-directory", str(folder), "--env-file", os.devnull,
           "--file", "-", "up", "--detach", "--no-build", "--pull", "never", "--force-recreate",
           data=json.dumps(config).encode(), timeout=45)


def rollout(configuration, target, deployment, image, values):
    namespace = "delivery-" + UUID(target).hex
    network = namespace + "-private"
    names = services_for(configuration, namespace)
    labels = {MANAGED: target, ATTEMPT: deployment, PROVIDER: configuration["provider"]}
    activate_network(network, target)
    temp_root = "/dev/shm" if Path("/dev/shm").is_dir() else None
    with tempfile.TemporaryDirectory(prefix="devsecops-runtime-", dir=temp_root) as workspace:
        folder = Path(workspace)
        for service in configuration["services"]:
            env_file(folder / (service["name"] + ".vars"), service, values)
        if configuration["provider"] == "docker":
            service = configuration["services"][0]
            replace_single(service, names[service["name"]], network, image, labels,
                           folder / (service["name"] + ".vars"))
        elif configuration["provider"] == "compose":
            replace_compose(configuration, namespace, names, network, image, labels, folder)
        else:
            raise DeliveryError("target_unavailable")
    destinations = verify_containers(names, network, image, target, deployment, configuration["provider"])
    return names, network, destinations


def probe(service, ip, timeout):
    start = time.monotonic()
    name, port = service["name"], service["port"]
    protocol = service["protocol"]
    endpoint = f"{protocol}://{ip}:{port}"
    status, reason = None, None
    try:
        if protocol == "http":
            endpoint += service["health_path"]
            connection = http.client.HTTPConnection(ip, port, timeout=timeout)
            try:
                connection.request("GET", service["health_path"], headers={"Connection": "close"})
                status = connection.getresponse().status
                if not 200 <= status < 300:
                    reason = "unexpected_status"
            finally:
                connection.close()
        else:
            with socket.create_connection((ip, port), timeout=timeout):
                pass
    except (OSError, http.client.HTTPException):
        reason = "connection_failed"
    return {"service": name, "endpoint": endpoint, "outcome": "failed" if reason else "passed",
            "duration_ms": round((time.monotonic() - start) * 1000), "response_status": status, "reason": reason}


def health_checks(configuration, destinations):
    deadline = time.monotonic() + configuration["health_timeout"]
    history = []
    services = configuration["services"]
    while time.monotonic() < deadline and len(history) + len(services) <= 120:
        records = [probe(service, destinations[service["name"]], min(2, max(.05, deadline - time.monotonic())))
                   for service in services]
        history.extend(records)
        if all(check["outcome"] == "passed" for check in records) and time.monotonic() <= deadline:
            return history, None
        time.sleep(min(configuration["health_interval"], max(0, deadline - time.monotonic())))
    return history, "health_failed"


def deliver(broker, job, target, catalog):
    lease = {"schema_version": 1, "target_id": target, "deployment_id": job["deployment_id"], "token": job["token"]}
    checks = []
    reason = None
    try:
        if job["schema_version"] != 1 or job["binding"]["target_id"] != target:
            raise DeliveryError("worker_error")
        archive, image = admitted_archive(catalog, job["binding"])
        authorization = broker.post("begin", lease)
        if authorization["state"] == "blocked":
            return
        docker("image", "load", data=archive, timeout=60)
        if docker("image", "inspect", "--format", "{{.Id}}", image).decode().strip() != image:
            raise DeliveryError("image_mismatch")
        configuration = authorization.pop("configuration")
        names, network, destinations = rollout(configuration, target, lease["deployment_id"], image, authorization.pop("values"))
        broker.post("report", {**lease, "phase": "running", "image_id": image})
        checks, reason = health_checks(configuration, destinations)
        verify_containers(names, network, image, target, lease["deployment_id"], configuration["provider"])
    except DeliveryError as exc:
        reason = str(exc)
    except (OSError, ValueError, KeyError, subprocess.SubprocessError, URLError):
        reason = "worker_error"
    broker.post("report", {**lease, "phase": "finish", "checks": checks, "reason": reason})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", default="https://localhost:8443")
    parser.add_argument("--ca", required=True)
    parser.add_argument("--target", required=True, action="append", type=UUID)
    parser.add_argument("--catalog", required=True, type=Path)
    parser.add_argument("--once", action="store_true")
    args = parser.parse_args()
    token = os.getenv("DELIVERY_WORKER_TOKEN", "")
    if len(token) < 32:
        parser.error("Set the enrolled worker token in the process environment.")
    broker = Broker(args.url, args.ca, token)
    lock_directory = Path.home() / ".cache"
    lock_directory.mkdir(mode=0o700, exist_ok=True)
    with (lock_directory / "devsecops-delivery.lock").open("a") as lock:
        if os.name == "nt":
            msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        while True:
            for identity in args.target:
                target = str(identity)
                try:
                    job = broker.post("claim", {"schema_version": 1, "target_id": target})
                    if job:
                        deliver(broker, job, target, args.catalog)
                except HTTPError as error:
                    print(f"Delivery broker reported HTTP {error.code}.", flush=True)
                except URLError:
                    print("Delivery broker unavailable.", flush=True)
            if args.once:
                return
            time.sleep(2)


if __name__ == "__main__":
    main()
