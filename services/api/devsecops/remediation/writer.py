"""Private Git writer. It never checks out or executes repository content."""

import base64
import hashlib
import os
import re
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory

from fastapi import Request

from ..agents.contracts import redact
from ..errors import Problem
from ..pipelines.fixtures import catalog
from ..pipelines.state import canonical_digest, now
from ..repositories.internal import require_service, service_app
from .contracts import Apply, Archive, Candidate

app = service_app("DevSecOps repository writer")
PATHS = {"remediation-build": "settings.json", "remediation-test": "calculator.js",
         "remediation-docker": "Dockerfile", "remediation-dependency": "package-lock.json"}
GIT_ENV = {
    "PATH": "/usr/bin:/bin", "LC_ALL": "C", "GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": "/dev/null",
    "GIT_TERMINAL_PROMPT": "0", "GIT_NO_REPLACE_OBJECTS": "1", "GIT_AUTHOR_NAME": "DevSecOps examples",
    "GIT_COMMITTER_NAME": "DevSecOps examples", "GIT_AUTHOR_EMAIL": "examples@example.invalid",
    "GIT_COMMITTER_EMAIL": "examples@example.invalid", "GIT_AUTHOR_DATE": "2026-12-10T00:00:00Z",
    "GIT_COMMITTER_DATE": "2026-12-10T00:00:00Z",
}


def sha256(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def git(repo: Path, *args: str, data: bytes | None = None, index: Path | None = None,
        missing_ok=False) -> bytes:
    env = {**GIT_ENV, **({"GIT_INDEX_FILE": str(index)} if index else {})}
    try:
        output = subprocess.run(
            ["git", "-c", "core.hooksPath=/dev/null", "-c", "commit.gpgsign=false", "--git-dir", str(repo), *args],
            input=data, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=8, env=env, check=True,
        )
    except subprocess.CalledProcessError as exc:
        if missing_ok and exc.returncode == 1:
            return b""
        raise Problem(422, "git_operation_denied", "Git could not validate the requested operation.") from None
    except (OSError, subprocess.TimeoutExpired):
        raise Problem(503, "repository_writer_unavailable", "The private Git service is temporarily unavailable.") from None
    return output.stdout


def repository(key: str) -> Path:
    directory = os.environ.get("REMEDIATION_REPOSITORIES")
    repo = Path(directory or "/unconfigured") / f"{key}.git"
    if not repo.is_dir():
        raise Problem(503, "local_writer_unconfigured", "The private Git repository has not been enrolled.")
    return repo


def candidate(repo: Path, body: Candidate, *, persist=False) -> dict:
    record = catalog().get(body.fixture, {})
    if record.get("sha") != body.base_sha or git(repo, "rev-parse", "--verify", "refs/heads/main").decode().strip() != body.base_sha:
        raise Problem(409, "stale_base", "The approved base is unavailable or the fixture base has advanced.")
    path = PATHS[body.fixture]
    prefix = f"--- a/{path}\n+++ b/{path}\n"
    if (not body.diff.startswith(prefix) or not body.diff.endswith("\n") or "\r" in body.diff
            or not all(line.startswith(("@@ ", " ", "-", "+")) for line in body.diff[len(prefix):].splitlines())
            or any(line.startswith(("--- ", "+++ ")) for line in body.diff[len(prefix):].splitlines())
            or redact(body.diff) != body.diff or len(body.diff.encode()) > 8000):
        raise Problem(422, "patch_content_denied", "The patch must contain a bounded diff for the enrolled file.")
    changes = [line for line in body.diff[len(prefix):].splitlines() if line.startswith(("+", "-"))]
    if not 2 <= len(changes) <= 12 or not re.fullmatch(rb"100644 blob [a-f0-9]{40}\t[^\n]+\n",
                                                      git(repo, "ls-tree", body.base_sha, "--", path)):
        raise Problem(422, "patch_path_denied", "Only small edits to the existing enrolled regular file are allowed.")
    with TemporaryDirectory(prefix="remediation-") as temporary:
        root = Path(temporary)
        index = root / "index"
        # Validation writes only into a disposable object database. The approved operation may
        # publish objects to the private bare repository before its atomic ref transaction.
        isolated = repo
        if not persist:
            isolated = root / "projection.git"
            git(isolated, "init", "--bare", "--object-format=sha1")
            (isolated / "objects" / "info" / "alternates").write_text(str(repo / "objects") + "\n")
        git(isolated, "read-tree", body.base_sha, index=index)
        git(isolated, "apply", "--cached", "--check", "--whitespace=error", data=body.diff.encode(), index=index)
        git(isolated, "apply", "--cached", "--whitespace=error", data=body.diff.encode(), index=index)
        changed = git(isolated, "diff", "--cached", "--name-only", "-z", body.base_sha, index=index)
        if changed != path.encode() + b"\0":
            raise Problem(422, "patch_path_denied", "The resulting change is outside the enrolled file.")
        original = git(repo, "show", f"{body.base_sha}:{path}").decode()
        modified = git(isolated, "show", f":{path}", index=index).decode()
        tree = git(isolated, "write-tree", index=index).decode().strip()
        commit = git(isolated, "commit-tree", tree, "-p", body.base_sha, "-m",
                     "Apply reviewed fixture remediation").decode().strip()
        if commit not in record.get("remediation_commits", {}):
            raise Problem(422, "patch_outside_qualification",
                          "The resulting repository tree is outside independently enrolled private runner coverage.")
    return {"commit": commit, "original": original, "modified": modified, "path": path,
            "checks": ["unified_diff", "existing_regular_file", "pinned_base", "applicability", "size_limits",
                       "allowed_file", "credential_pattern_check", "qualified_tree"]}


def branch_name(body: Apply | Archive) -> str:
    scope = body.binding if isinstance(body, Apply) else body
    return f"remediation/{scope.organization_id.hex}/{scope.project_id.hex}/{body.approval_id.hex}"


@app.get("/health")
def health():
    return {"status": "available"}


@app.post("/v1/validate")
def validate(body: Candidate, request: Request):
    require_service(request, "REMEDIATION_TOKEN")
    return candidate(repository(body.fixture), body)


@app.post("/v1/apply")
def apply(body: Apply, request: Request):
    require_service(request, "REMEDIATION_TOKEN")
    binding = body.binding
    if (body.expires_at.tzinfo is None or body.expires_at <= now() or binding.fixture != body.fixture
            or binding.base_sha != body.base_sha or binding.checksum != sha256(body.diff.encode())
            or canonical_digest(binding.model_dump(mode="json")) != body.binding_digest):
        raise Problem(409, "execution_capability_invalid", "The approval capability does not authorize this patch.")
    repo = repository(body.fixture)
    verified = candidate(repo, body)
    branch = branch_name(body)
    ref = f"refs/heads/{branch}"
    existing = git(repo, "rev-parse", "--verify", "--quiet", ref, missing_ok=True).decode().strip()
    commit = verified["commit"]
    if existing != commit:
        if existing:
            raise Problem(409, "branch_conflict", "The isolated branch already points to a different commit.")
        candidate(repo, body, persist=True)
        if body.expires_at <= now():
            raise Problem(409, "execution_capability_expired", "The approval expired before branch creation.")
        try:
            git(repo, "update-ref", "--stdin", data=(
                f"start\nverify refs/heads/main {body.base_sha}\ncreate {ref} {commit}\nprepare\ncommit\n"
            ).encode())
        except Problem:
            if git(repo, "rev-parse", "--verify", "--quiet", ref, missing_ok=True).decode().strip() != commit:
                raise
    return {"adapter": "local_git", "branch": branch, "commit": commit,
            "remote_request": {"state": "blocked", "reason": "live_provider_write_unqualified"}}


@app.post("/v1/archive")
def archive(body: Archive, request: Request):
    require_service(request, "EXECUTION_SOURCE_TOKEN")
    repo = repository(body.fixture)
    target = git(repo, "rev-parse", "--verify", f"refs/heads/{branch_name(body)}").decode().strip()
    if target != body.commit:
        raise Problem(409, "branch_commit_mismatch", "The isolated branch does not contain the approved commit.")
    result = git(repo, "archive", "--format=tar.gz", "--prefix=snapshot/", target)
    if catalog().get(body.fixture, {}).get("remediation_commits", {}).get(target) != sha256(result):
        raise Problem(409, "archive_integrity_error", "The archive does not match the enrolled private runner manifest.")
    return {"archive": base64.b64encode(result).decode()}
