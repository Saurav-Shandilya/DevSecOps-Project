import hashlib
import json
import os
from pathlib import Path

from ..errors import Problem


def catalog() -> dict:
    directory = os.getenv("EXECUTION_FIXTURE_CATALOG")
    if not directory:
        return {}
    return json.loads((Path(directory) / "catalog.json").read_bytes())


def archive(key: str, sha: str) -> bytes:
    record = catalog().get(key)
    if not record or record["sha"] != sha:
        raise Problem(409, "fixture_commit_unavailable", "The selected demonstration commit is unavailable.")
    data = (Path(os.environ["EXECUTION_FIXTURE_CATALOG"]) / f"{key}.tgz").read_bytes()
    if hashlib.sha256(data).hexdigest() != record["sha256"]:
        raise Problem(503, "fixture_integrity_error", "The demonstration archive did not match its manifest.")
    return data
