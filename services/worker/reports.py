"""Parse bounded, genuine test runner output."""

import json
import re
from xml.etree import ElementTree


def report(passed: int, failed: int, skipped: int, framework: str, *, seconds=None, details=None) -> dict:
    return {"framework": framework, "passed": passed, "failed": failed, "skipped": skipped,
            "seconds": seconds, "details": [line[:300] for line in (details or [])[:30]]}


def junit(raw: bytes) -> dict | None:
    upper = raw.upper()
    if len(raw) > 512_000 or b"<!DOCTYPE" in upper or b"<!ENTITY" in upper:
        return None
    try:
        root = ElementTree.fromstring(raw)
        cases = root.findall(".//testcase")
        if not cases:
            return None
        failed = [case for case in cases if case.find("failure") is not None or case.find("error") is not None]
        skipped = len([case for case in cases if case.find("skipped") is not None])
        return report(len(cases) - len(failed) - skipped, len(failed), skipped, "JUnit XML",
                      seconds=min(3600, sum(float(case.get("time", 0)) for case in cases)),
                      details=[case.get("name", "test") for case in failed])
    except (ValueError, ElementTree.ParseError):
        return None


def parse(output: str, report_format: str, xml: bytes | None = None) -> dict | None:
    if xml and (parsed := junit(xml)):
        return parsed
    if report_format == "go_json":
        found, details = {}, []
        for line in output.splitlines():
            try:
                value = json.loads(line)
            except ValueError:
                continue
            if not isinstance(value, dict):
                continue
            if value.get("Test") and value.get("Action") in ("pass", "fail", "skip"):
                name = (value.get("Package"), value["Test"])
                found[name] = value["Action"]
                if value["Action"] == "fail":
                    details.append(str(value["Test"]))
        if found:
            return report(*(list(found.values()).count(kind) for kind in ("pass", "fail", "skip")),
                          "Go test", details=details)
    if report_format == "tap":
        counts = [re.findall(rf"^# {key} (\d+)$", output, re.M) for key in ("pass", "fail", "skipped")]
        if all(counts):
            return report(*(int(item[-1]) for item in counts), "Node TAP",
                          details=re.findall(r"^not ok \d+ - (.+)$", output, re.M))
    if report_format == "unittest":
        ran = re.search(r"Ran (\d+) tests? in ([\d.]+)s", output)
        if ran:
            counts = {key: int(count) for key, count in re.findall(r"(failures|errors|skipped)=(\d+)", output)}
            failures = counts.get("failures", 0) + counts.get("errors", 0)
            skipped = counts.get("skipped", 0)
            return report(max(0, int(ran[1]) - failures - skipped), failures, skipped, "unittest",
                          seconds=float(ran[2]), details=re.findall(r"^(?:FAIL|ERROR): (.+)$", output, re.M))
    return None
