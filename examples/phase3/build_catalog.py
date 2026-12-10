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
    }) for key, label in (("build", "Build manifest"), ("test", "Application test"), ("docker", "Dockerfile"))},
    "security": ("security", "Synthetic security coverage", {
        "python": ["python -m compileall -q .", "python -m unittest -v"],
        "node": ["npm run build", "node --test"],
    }),
    "node": ("node", "Node build and tests", {"node": ["npm run build", "npm run test", "node --test"]}),
    "python": ("python", "Python tests", {"python": ["python -m compileall -q .", "python -m unittest -v"]}),
    "go": ("go", "Go build and tests", {"go": ["go build -o dist/example .", "go test -json ./..."]}),
    "multi": ("multi", "Node and Python services", {
        "node": ["npm run build", "npm run test", "node --test"],
        "python": ["python -m compileall -q .", "python -m unittest -v"],
    }),
    "build-failure": ("node", "Intentional build failure", {"node": ["npm run build", "node --test"]}),
    "test-failure": ("node", "Intentional test failure", {"node": ["npm run build", "node --test"]}),
    "timeout": ("node", "Long-running build", {"node": ["npm run build", "node --test"]}),
}


def run(repo: Path, *args: str) -> bytes:
    fixed = {
        "GIT_AUTHOR_NAME": "DevSecOps examples", "GIT_COMMITTER_NAME": "DevSecOps examples",
        "GIT_AUTHOR_EMAIL": "examples@example.invalid", "GIT_COMMITTER_EMAIL": "examples@example.invalid",
        "GIT_AUTHOR_DATE": "2026-12-10T00:00:00Z", "GIT_COMMITTER_DATE": "2026-12-10T00:00:00Z",
        "GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": "/dev/null",
    }
    return subprocess.check_output(["git", "-C", str(repo), *args], env={**os.environ, **fixed})


def main(destination: Path, seeds: Path | None = None):
    destination.mkdir(parents=True, exist_ok=True)
    if seeds:
        seeds.mkdir(parents=True, exist_ok=True)
    catalog = {}
    for key, (source, label, commands) in DEFINITIONS.items():
        with tempfile.TemporaryDirectory(prefix="devsecops-fixture-") as temporary:
            repo = Path(temporary) / "repo"
            shutil.copytree(EXAMPLES / source, repo)
            variants = {
                "build-failure": ("build.js", "console.error('Controlled fixture build error'); process.exit(2);\n"),
                "test-failure": ("app.test.js", "require('node:test')('fails', () => { throw Error('Controlled fixture test error'); });\n"),
                "timeout": ("build.js", "console.log('Waiting inside fixture build'); setTimeout(() => {}, 120000);\n"),
            }
            if key in variants:
                name, content = variants[key]
                (repo / name).write_text(content)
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
    (destination / "catalog.json").write_text(json.dumps(catalog, indent=2) + "\n")


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("destination", type=Path)
    parser.add_argument("--seeds", type=Path)
    args = parser.parse_args()
    main(args.destination, args.seeds)
