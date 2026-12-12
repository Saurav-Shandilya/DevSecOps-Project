"""Approved base image families for canonical plans and provider export."""

import re

from ..errors import Problem

VERSIONS = {
    "node": ("22", "20", "24"),
    "python": ("3.12", "3.11", "3.13", "3.14"),
    "maven": ("21", "17"),
    "gradle": ("21", "17"),
    "go": ("1.24", "1.23", "1.25", "1.26", "1.22", "1.21", "1.20"),
    "static": ("12",),
}
FORMATS = {
    "node": "node:{}-bookworm-slim",
    "python": "python:{}-slim-bookworm",
    "maven": "maven:3.9-eclipse-temurin-{}",
    "gradle": "gradle:8-jdk{}",
    "go": "golang:{}-bookworm",
    "static": "debian:bookworm-slim",
}


def runtime_image(runtime: str, requested: str = "", *, field: str = "runtime_version") -> str:
    supported = VERSIONS[runtime]
    tag = FORMATS[runtime]
    if not requested or runtime == "static":
        return tag.format(supported[0])
    matching = re.fullmatch(r"\s*(>=|>|==|=|~|\^)?\s*(?:v|go)?(\d+(?:\.\d+){0,2})(?:\.x)?\s*", requested)
    if matching:
        compare, version = matching.groups()
        # Go manifests can include a patch version, while approved images track each minor series.
        series = ".".join(version.split(".")[:2]) if runtime == "go" else version
        try:
            target = tuple(map(int, version.split(".")))
            values = [value for value in supported if (
                tuple(map(int, value.split("."))) >= target if compare == ">=" else
                tuple(map(int, value.split("."))) > target if compare == ">" else
                value == series or value.startswith(series + ".")
            )]
        except ValueError:
            values = []
        if values:
            return tag.format(values[0])
    message = "Choose an approved runtime version for this service: " + ", ".join(supported) + "."
    code = "runtime_version_unavailable"
    raise Problem(422, code, message, issues=[{"field": field, "code": code, "message": message}])
