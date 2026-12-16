"""Resolve preapproved, commit-scoped offline scan subjects from the runner."""

import hashlib
import ipaddress
import json
import os
import re
from pathlib import Path
from urllib.parse import urlsplit
from uuid import UUID

MAX_IMAGE = 128 * 1024 * 1024


def _approved(source: dict, setting: str, extension: str, formats: set[str], maximum: int):
    configured = os.getenv(setting)
    if not configured:
        return None
    organization, project = (str(UUID(source[key])) for key in ("organization_id", "project_id"))
    commit = source["commit_sha"]
    if not re.fullmatch(r"[a-f0-9]{40,64}", commit):
        return None
    root = Path(configured)
    try:
        with (root / organization / project / f"{commit}.json").open("rb") as descriptor:
            binding = json.loads(descriptor.read(8192))
        digest = binding["sha256"]
        kind = binding["format"]
        if binding["commit_sha"] != commit or not re.fullmatch(r"[a-f0-9]{64}", digest):
            return None
        if kind not in formats:
            return None
        blob_path = root / "blobs" / (digest + "." + extension)
        if blob_path.is_symlink():
            return None
        flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0)
        with os.fdopen(os.open(blob_path, flags), "rb") as archive:
            data = archive.read(maximum + 1)
        if not data or len(data) > maximum or hashlib.sha256(data).hexdigest() != digest:
            return None
        return data, kind, "sha256:" + digest
    except (OSError, ValueError, KeyError, TypeError):
        return None


def approved_image(source: dict) -> tuple[bytes, str, str] | None:
    return _approved(source, "DEVSECOPS_OCI_CATALOG", "tar", {"oci-archive", "docker-archive"}, MAX_IMAGE)


def approved_har(source: dict) -> tuple[bytes, str, str] | None:
    subject = _approved(source, "DEVSECOPS_HAR_CATALOG", "har", {"har"}, 1_500_000)
    if not subject:
        return None
    try:
        entries = json.loads(subject[0])["log"]["entries"]
        if not isinstance(entries, list) or not 1 <= len(entries) <= 100:
            return None
        origins = set()
        for entry in entries:
            request, response = entry["request"], entry["response"]
            url = urlsplit(request["url"])
            if url.scheme not in {"http", "https"} or url.username or url.password or url.query or url.fragment:
                return None
            host = ipaddress.ip_address(url.hostname)
            if not (host.is_loopback or host.is_private and not host.is_link_local and not host.is_unspecified):
                return None
            if request["method"] not in {"GET", "HEAD"} or "postData" in request:
                return None
            if not 100 <= response["status"] <= 599:
                return None
            origins.add((url.scheme, host, url.port))
            for message in (request, response):
                if message.get("cookies") or any(header["name"].lower() in {
                    "authorization", "proxy-authorization", "cookie", "set-cookie", "api-key", "x-api-key",
                } for header in message["headers"]):
                    return None
        return subject if len(origins) == 1 else None
    except (ValueError, TypeError, KeyError, AttributeError):
        return None
