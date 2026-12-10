"""Deterministic selection. Scanner identifiers are part of the worker protocol."""

from typing import Literal

Scanner = Literal["semgrep", "bandit", "gosec", "gitleaks", "trivy", "grype", "hadolint", "syft", "trivy-image",
                  "grype-image", "zap", "snyk"]
LABELS = {
    "semgrep": "Semgrep", "bandit": "Bandit", "gosec": "Gosec", "gitleaks": "Gitleaks",
    "trivy": "Trivy filesystem", "grype": "Grype filesystem", "hadolint": "Hadolint",
    "syft": "Syft SBOM", "trivy-image": "Trivy image", "grype-image": "Grype image",
    "zap": "OWASP ZAP (passive)", "snyk": "Snyk",
}
SEVERITIES = {"unknown": 0, "info": 1, "low": 2, "medium": 3, "high": 4, "critical": 5}
SCA = {"trivy", "grype", "trivy-image", "grype-image", "snyk"}
DB_AGE = {"trivy": 72, "grype": 120, "trivy-image": 72, "grype-image": 120}
UNAVAILABLE = {
    "snyk": "An optional, authorized Snyk connector is required.",
}


def selections(evidence: dict, build: dict) -> list[tuple[str, int, str, str]]:
    languages = {language.lower() for language in evidence.get("languages", [])}
    languages.update(service.get("language", "").lower() for service in evidence.get("services", []))
    files = tuple(evidence.get("manifests", []))
    dockerfiles = tuple(evidence.get("dockerfiles", []))
    framework = build.get("framework", "").lower()
    app = bool(framework or languages)
    found = [("gitleaks", 4, ".", "Scan the pinned source tree for committed secret patterns.")]
    if app:
        found.append(("semgrep", 4, ".", "The detected project contains source covered by the local SAST ruleset."))
    if "python" in languages or framework in {"fastapi", "flask", "django", "python"}:
        found.append(("bandit", 4, ".", "Python source was detected."))
    if "go" in languages or framework == "go":
        found.append(("gosec", 4, ".", "Go source was detected."))
    if files:
        found.extend([
            ("trivy", 4, ".", "Detected manifests and lockfiles support dependency inventory and vulnerability checks."),
            ("grype", 4, ".", "The source tree has dependency manifests for an additional advisory match."),
            ("syft", 7, ".", "Generate a CycloneDX inventory from the detected project manifests."),
        ])
    for path in dockerfiles[:8]:
        found.append(("hadolint", 5, path, "Project detection found this Dockerfile."))
    if dockerfiles:
        found.extend([
            ("trivy-image", 5, ".", "Scan an approved image archive bound to this project and commit."),
            ("grype-image", 5, ".", "Cross-check packages in an approved commit-scoped image archive."),
        ])
    web = {"fastapi", "flask", "django", "express", "react", "vite", "next.js"}
    if framework in web or evidence.get("execution_profile") == "synthetic-security" or any(
        item.get("framework", "").lower() in web for item in evidence.get("services", [])
    ):
        found.append(("zap", 6, ".", "Analyze admitted functional traffic offline with ZAP passive rules."))
    return found
