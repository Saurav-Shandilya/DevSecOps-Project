"""Allowlisted projections of scanner JSON. Never store snippets or secret match text."""

import re
from collections.abc import Iterable
from pathlib import PurePosixPath

from .catalog import SEVERITIES

TOKEN = re.compile(r"^[a-zA-Z0-9][a-zA-Z0-9_:@.*/+~,=!?(){}%#-]{0,249}$")
ADVISORY = re.compile(r"(?:CVE-[0-9]{4}-[0-9]{4,}|GHSA-[a-z0-9]{4}-[a-z0-9]{4}-[a-z0-9]{4})", re.I)
CWE = re.compile(r"(?:CWE-)?([0-9]{1,5})", re.I)
SECRET_FORMAT = re.compile(r"(?i)(gh[pousr]_[a-z0-9]{20,}|AKIA[A-Z0-9]{16}|sk_(?:live|test)_[a-z0-9]{12,}|glpat-[\w-]{12,})")
LIMIT = 2500
SEVERITY_ALIAS = {"warning": "medium", "warn": "medium", "error": "high", "note": "info",
                  "information": "info", "informational": "info", "negligible": "low"}


class InvalidReport(ValueError):
    pass


def item(value):
    return value if isinstance(value, dict) else {}


def rows(value) -> list:
    return value[:LIMIT + 1] if isinstance(value, list) else []


def token(value) -> str:
    if not isinstance(value, str) or not TOKEN.fullmatch(value) or SECRET_FORMAT.search(value):
        return ""
    return value


def path(value) -> str:
    if not isinstance(value, str):
        return ""
    value = value.removeprefix("/workspace/").removeprefix("/src/").removeprefix("./")
    parts = PurePosixPath(value).parts
    if value.startswith("/") or ".." in parts or "\\" in value or len(value) > 250 or SECRET_FORMAT.search(value):
        return ""
    return value if all(re.fullmatch(r"[a-zA-Z0-9_.@+() -]+", part) for part in parts) else ""


def number(value) -> int | None:
    return value if isinstance(value, int) and not isinstance(value, bool) and 0 < value <= 10_000_000 else None


def severity(value) -> str:
    label = str(value).lower()
    return label if label in SEVERITIES else SEVERITY_ALIAS.get(label, "unknown")


def cwe(values: Iterable) -> list[str]:
    cleaned = set()
    for value in values:
        match = CWE.match(str(value))
        if match:
            cleaned.add("CWE-" + match[1])
    return sorted(cleaned)[:10]


def identifiers(values: Iterable) -> list[str]:
    found = {match.group(0).upper() for value in values if isinstance(value, str) for match in ADVISORY.finditer(value[:320])}
    return sorted(found, key=lambda name: (not name.startswith("CVE-"), name))[:15]


def fingerprint(record: dict) -> tuple:
    if record["category"] == "dependency" and record["advisories"] and record["package"]:
        coordinates = record["purl"].split("?", 1)[0].split("#", 1)[0]
        return ("dependency", record["advisories"][0], coordinates or record["package"].casefold(),
                record["installed"])
    return (record["scanner"], record["rule"], record["file"], record["line"], record["package"], record["installed"])


def finding(scanner, category, rule, reported, *, file="", line=None, weaknesses=(), aliases=(), package="",
            installed="", fixed="", purl="") -> dict | None:
    rule = token(rule)
    if not rule:
        return None
    advisories = identifiers([rule, *aliases])
    guidance = {
        "secret": "Rotate or revoke any real credential, remove exposed values, and review repository history.",
        "dependency": "Confirm the installed version and upgrade to a supported fixed release where available.",
        "configuration": "Review the referenced configuration and apply the scanner rule's recommendation.",
        "source": "Review the referenced source and apply the rule-specific secure coding guidance.",
        "passive": "Review this passive observation in the approved test environment.",
    }
    return {"scanner": scanner, "category": category, "rule": rule, "severity": severity(reported), "file": path(file),
            "line": number(line), "cwe": cwe(weaknesses), "advisories": advisories, "package": token(package),
            "installed": token(installed), "fixed": token(fixed), "purl": token(purl), "remediation": guidance[category]}


def source_records(scanner, raw) -> Iterable:
    if scanner == "semgrep":
        for entry in rows(raw["results"]):
            node = item(entry)
            extra = item(node.get("extra"))
            weaknesses = item(extra.get("metadata")).get("cwe")
            yield finding(scanner, "source", node.get("check_id"), extra.get("severity"), file=node.get("path"),
                          line=item(node.get("start")).get("line"), weaknesses=rows(weaknesses))
    elif scanner == "bandit":
        for entry in rows(raw["results"]):
            node = item(entry)
            yield finding(scanner, "source", node.get("test_id"), node.get("issue_severity"), file=node.get("filename"),
                          line=node.get("line_number"), weaknesses=[item(node.get("issue_cwe")).get("id")])
    elif scanner == "gosec":
        for entry in rows(raw.get("Issues")):
            node = item(entry)
            start = str(node.get("line", "")).split("-")[0]
            yield finding(scanner, "source", node.get("rule_id"), node.get("severity"), file=node.get("file"),
                          line=int(start) if start.isascii() and start.isdecimal() and len(start) < 9 else None,
                          weaknesses=[item(node.get("cwe")).get("id")])


def dependency_records(scanner, raw) -> Iterable:
    if scanner.startswith("trivy"):
        for entry in rows(raw.get("Results")):
            target = item(entry)
            for data in rows(target.get("Vulnerabilities")):
                node = item(data)
                yield finding(scanner, "dependency", node.get("VulnerabilityID"), node.get("Severity"),
                              file=target.get("Target"), package=node.get("PkgName"), installed=node.get("InstalledVersion"),
                              fixed=node.get("FixedVersion"), purl=item(node.get("PkgIdentifier")).get("PURL"),
                              aliases=rows(node.get("References")), weaknesses=rows(node.get("CweIDs")))
            for data in rows(target.get("Misconfigurations")):
                node = item(data)
                yield finding(scanner, "configuration", node.get("ID"), node.get("Severity"), file=target.get("Target"),
                              line=item(item(node.get("CauseMetadata")).get("Code")).get("StartLine"))
    elif scanner.startswith("grype"):
        for entry in rows(raw.get("matches")):
            node = item(entry)
            vuln, pkg = item(node.get("vulnerability")), item(node.get("artifact"))
            related = [item(value).get("id") for value in rows(node.get("relatedVulnerabilities"))]
            versions = rows(item(vuln.get("fix")).get("versions"))
            yield finding(scanner, "dependency", vuln.get("id"), vuln.get("severity"), package=pkg.get("name"),
                          installed=pkg.get("version"), fixed=versions[0] if versions else "", purl=pkg.get("purl"),
                          aliases=related)


def parse(scanner: str, raw) -> tuple[list[dict], list[dict], bool]:
    shapes = {"semgrep": "results", "bandit": "results", "gosec": "Issues", "trivy": "Results", "trivy-image": "Results",
              "grype": "matches", "grype-image": "matches", "syft": "components", "zap": "site"}
    if scanner in {"gitleaks", "hadolint"}:
        if not isinstance(raw, list):
            raise InvalidReport("Expected a scanner result list.")
    elif scanner not in shapes or not isinstance(raw, dict) or shapes[scanner] not in raw:
        raise InvalidReport("Expected a recognized scanner report.")
    else:
        entries = raw[shapes[scanner]]
        if not isinstance(entries, list) and not (
            entries is None and scanner in {"gosec", "trivy", "trivy-image"}
        ):
            raise InvalidReport("Expected a recognized scanner result list.")
    if scanner in {"semgrep", "bandit"} and raw.get("errors"):
        raise InvalidReport("The scanner reported incomplete source coverage.")
    if scanner == "gosec" and any(raw.get("Golang errors", {}).values()):
        raise InvalidReport("The scanner reported incomplete Go source coverage.")
    result, components = [], []
    if scanner in {"semgrep", "bandit", "gosec"}:
        result.extend(source_records(scanner, raw))
    elif scanner.startswith(("trivy", "grype")):
        result.extend(dependency_records(scanner, raw))
    elif scanner in {"gitleaks", "hadolint"}:
        for entry in rows(raw):
            node = item(entry)
            if scanner == "gitleaks":
                result.append(finding(scanner, "secret", node.get("RuleID"), "high", file=node.get("File"),
                                      line=node.get("StartLine")))
            else:
                result.append(finding(scanner, "configuration", node.get("code"), node.get("level"),
                                      file=node.get("file"), line=node.get("line")))
    elif scanner == "syft":
        if raw.get("bomFormat") != "CycloneDX":
            raise InvalidReport("A CycloneDX component report is required.")
        for entry in rows(raw["components"]):
            node = item(entry)
            name = token(node.get("name"))
            if name:
                components.append({"name": name, "version": token(node.get("version")),
                                   "purl": token(node.get("purl")), "type": token(node.get("type"))})
    elif scanner == "zap":
        for site in rows(raw["site"]):
            for entry in rows(item(site).get("alerts")):
                node = item(entry)
                rank = {"0": "info", "1": "low", "2": "medium", "3": "high"}
                result.append(finding(scanner, "passive", str(node.get("pluginid", "")),
                                      rank.get(str(node.get("riskcode")), "unknown"), weaknesses=[node.get("cweid")]))
    raw_total = len(raw) if isinstance(raw, list) else len(raw.get(shapes[scanner]) or [])
    truncated = raw_total > LIMIT or len(result) > LIMIT or len(components) > LIMIT
    if scanner.startswith("trivy"):
        truncated = truncated or any(len(item(row).get(key) or []) > LIMIT for row in rows(raw.get("Results"))
                                    for key in ("Vulnerabilities", "Misconfigurations"))
    if any(value is None for value in result):
        raise InvalidReport("A scanner result has no admissible rule identifier.")
    return result[:LIMIT], components[:LIMIT], truncated
