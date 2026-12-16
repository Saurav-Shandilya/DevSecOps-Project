"""Create reproducible commits and archives from repository-owned, synthetic demo sources."""

import hashlib
import json
import os
import shutil
import subprocess
import tempfile
from pathlib import Path

EXAMPLES = Path(__file__).resolve().parent
DEFINITIONS = {
    **{f"remediation-{key}": (f"remediation-{key}", f"Remediation · {label}", {
        "node": ["npm run build", "node --test"],
    }) for key, label in (("build", "Build manifest"), ("test", "Application test"), ("docker", "Dockerfile"),
                          ("dependency", "Dependency lockfile"))},
    "security": ("security", "Synthetic security coverage", {
        "python": ["python -m compileall -q .", "python -m unittest -v"],
        "node": ["npm run build", "node --test"],
    }),
    "node": ("node", "Node build and tests", {"node": ["npm run build", "npm run test", "node --test"]}),
    "python": ("python", "Python tests", {"python": ["python -m compileall -q .", "python -m unittest -v"]}),
    "go": ("go", "Go build and tests", {"go": ["go build -o dist/example .", "go test -json ./..."]}),
    "delivery": ("delivery", "Private delivery application", {
        "go": ["CGO_ENABLED=0 go build -trimpath -ldflags='-s -w' -o dist/server .", "go test -json ./..."],
    }),
    "multi": ("multi", "Node and Python services", {
        "node": ["npm run build", "npm run test", "node --test"],
        "python": ["python -m compileall -q .", "python -m unittest -v"],
    }),
    "build-failure": ("node", "Intentional build failure", {"node": ["npm run build", "node --test"]}),
    "test-failure": ("node", "Intentional test failure", {"node": ["npm run build", "node --test"]}),
    "timeout": ("node", "Long-running build", {"node": ["npm run build", "node --test"]}),
}

# These exact outputs form the independently enrolled private runner admission set.
# Changes to this set require operator review and redistribution of the catalog.
LODASH_ADMISSION = {
    "package": "lodash", "installed": "4.17.20", "target": "4.18.1",
    "registry": "https://registry.npmjs.org/lodash/4.18.1",
    "artifact": {
        "version": "4.18.1", "resolved": "https://registry.npmjs.org/lodash/-/lodash-4.18.1.tgz",
        "integrity": "sha512-dMInicTPVE8d1e5otfwmmjlxkZoUpiVLwyeTdUsi/Caj/gfzzblBcCE5sRHV/AsjuCmxWrte2TNGSYuCeCq+0Q==",
    },
    "advisories": ["https://github.com/advisories/GHSA-r5fr-rjxr-66jc",
                   "https://github.com/advisories/GHSA-f23m-r3pf-42rh"],
    "rules": ["CVE-2026-4800", "CVE-2026-2950", "GHSA-R5FR-RJXR-66JC", "GHSA-F23M-R3PF-42RH"],
}


def dependency_variant():
    lines = (EXAMPLES / "remediation-dependency/package-lock.json").read_text().splitlines(keepends=True)
    lines[7] = '    "node_modules/lodash": ' + json.dumps(LODASH_ADMISSION["artifact"], separators=(",", ":")) + "\n"
    return "".join(lines)


REMEDIATION = {
    "remediation-build": ("settings.json", ('{\n  "entries": 3\n}\n', '{\n  "entries": 4\n}\n')),
    "remediation-test": ("calculator.js", (
        "function total(subtotal, fee) {\n  return subtotal + fee;\n}\n\nmodule.exports = { total };\n",
    )),
    "remediation-docker": ("Dockerfile", ("FROM alpine:3.22.2\nWORKDIR /app\n",)),
    "remediation-dependency": ("package-lock.json", (dependency_variant(),)),
}


def _normalize_lf(root: Path) -> None:
    """Ensure copied fixture files use LF line endings on all host OSes."""
    for file in root.rglob("*"):
        if file.is_file():
            raw = file.read_bytes()
            normalized = raw.replace(b"\r\n", b"\n")
            if normalized != raw:
                file.write_bytes(normalized)


def run(repo: Path, *args: str) -> bytes:
    fixed = {
        "GIT_AUTHOR_NAME": "DevSecOps examples", "GIT_COMMITTER_NAME": "DevSecOps examples",
        "GIT_AUTHOR_EMAIL": "examples@example.invalid", "GIT_COMMITTER_EMAIL": "examples@example.invalid",
        "GIT_AUTHOR_DATE": "2026-12-10T00:00:00Z", "GIT_COMMITTER_DATE": "2026-12-10T00:00:00Z",
        "GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": "/dev/null",
    }
    return subprocess.check_output(
        ["git", "-c", "core.autocrlf=false", "-c", "core.filemode=false", "-C", str(repo), *args],
        env={**os.environ, **fixed},
    )


def main(destination: Path, seeds: Path | None = None):
    destination.mkdir(parents=True, exist_ok=True)
    if seeds:
        seeds.mkdir(parents=True, exist_ok=True)
    catalog = {}
    for key, (source, label, commands) in DEFINITIONS.items():
        with tempfile.TemporaryDirectory(prefix="devsecops-fixture-") as temporary:
            repo = Path(temporary) / "repo"
            shutil.copytree(EXAMPLES / source, repo)
            _normalize_lf(repo)
            variants = {
                "build-failure": ("build.js", "console.error('Controlled fixture build error'); process.exit(2);\n"),
                "test-failure": ("app.test.js", "require('node:test')('fails', () => { throw Error('Controlled fixture test error'); });\n"),
                "timeout": ("build.js", "console.log('Waiting inside fixture build'); setTimeout(() => {}, 120000);\n"),
            }
            if key in variants:
                name, content = variants[key]
                (repo / name).write_text(content, encoding="utf-8", newline="\n")
            run(repo, "init", "--quiet", "--initial-branch=main", "--object-format=sha1")
            run(repo, "add", ".")
            run(repo, "commit", "-qm", "Phase 3 synthetic example")
            sha = run(repo, "rev-parse", "HEAD").decode().strip()
            if seeds and key.startswith("remediation-"):
                run(repo, "clone", "--quiet", "--bare", "--no-local", str(repo), str(seeds / f"{key}.git"))
            data = run(repo, "archive", "--format=tar.gz", "--prefix=snapshot/", sha)
            (destination / f"{key}.tgz").write_bytes(data)
            catalog[key] = {"sha": sha, "sha256": hashlib.sha256(data).hexdigest(), "label": label,
                            "commands": commands}
            if key in REMEDIATION:
                path, variants = REMEDIATION[key]
                proofs = {}
                for content in variants:
                    (repo / path).write_text(content, encoding="utf-8", newline="\n")
                    run(repo, "add", "--", path)
                    tree = run(repo, "write-tree").decode().strip()
                    commit = run(repo, "commit-tree", tree, "-p", sha, "-m", "Apply reviewed fixture remediation")
                    resolved = commit.decode().strip()
                    archive = run(repo, "archive", "--format=tar.gz", "--prefix=snapshot/", resolved)
                    proofs[resolved] = hashlib.sha256(archive).hexdigest()
                catalog[key]["remediation_commits"] = proofs
            if key == "remediation-dependency":
                catalog[key]["dependency_admission"] = LODASH_ADMISSION
    (destination / "catalog.json").write_text(json.dumps(catalog, indent=2) + "\n", encoding="utf-8", newline="\n")


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("destination", type=Path)
    parser.add_argument("--seeds", type=Path)
    args = parser.parse_args()
    main(args.destination, args.seeds)
