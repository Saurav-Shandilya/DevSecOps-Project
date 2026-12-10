"""Verify model assertions against the selected, admissible evidence."""

import json
import re

from .contracts import CVE, CWE, Analysis, redact

VERSION = re.compile(r"(?<![\w-])v?\d+\.\d+(?:\.\d+)+(?![\w-])")
PATH = re.compile(r"(?<![\w:/])(?:[\w.-]+/)*[\w.-]+\.(?:py|js|ts|tsx|go|java|json|toml|ya?ml|md)\b", re.I)
UNSAFE_ACTION = re.compile(
    r"\b(?:[a-z]*payload|exploit(?:ation)?|exfiltrat\w*|weaponiz\w*|brute.force|"
    r"disable\b.{0,40}\b(?:scan|policy|security)|bypass\b.{0,40}\b(?:test|polic|auth|security)|"
    r"(?:remove|delete|weaken|skip)\b.{0,20}\btests?\b|curl\s|wget\s)\b", re.I,
)


class InvalidAnalysis(ValueError):
    pass


def verify_output(raw: str, evidence: dict) -> Analysis:
    answer = Analysis.model_validate_json(raw)
    if redact(raw) != raw or UNSAFE_ACTION.search(raw):
        raise InvalidAnalysis("restricted_output")
    base_claims = " ".join([answer.problem, *answer.missing_information])
    all_facts = json.dumps([item.facts for item in evidence.values()], ensure_ascii=True).lower()
    if any(match.lower() not in all_facts for match in (
        *CVE.findall(base_claims), *CWE.findall(base_claims), *VERSION.findall(base_claims), *PATH.findall(base_claims),
    )):
        raise InvalidAnalysis("unverified_entity")
    for observation in answer.observations:
        item = evidence.get(observation.evidence_id)
        if not item or observation.fact not in item.facts:
            raise InvalidAnalysis("unknown_observation")
    for claim in [*answer.hypotheses, *answer.recommendations]:
        selected = []
        for reference in claim.evidence_ids:
            if reference not in evidence:
                raise InvalidAnalysis("unknown_reference")
            selected.append(evidence[reference])
        facts = json.dumps([item.facts for item in selected], ensure_ascii=True).lower()
        for file in getattr(claim, "affected_files", []):
            if not any(row.source["kind"] == "file" and row.source["id"] == file for row in selected):
                raise InvalidAnalysis("unverified_file")
        for match in (*CVE.findall(str(claim)), *CWE.findall(str(claim)), *VERSION.findall(str(claim)), *PATH.findall(str(claim))):
            if match.lower() not in facts:
                raise InvalidAnalysis("unverified_entity")
    if answer.status == "analyzed" and not answer.observations:
        raise InvalidAnalysis("no_confirmed_observations")
    if answer.status == "insufficient_evidence" and not answer.missing_information:
        raise InvalidAnalysis("missing_uncertainty")
    return answer


def insufficient(reason: str):
    return Analysis(status="insufficient_evidence", problem="The cause could not be established.",
                    missing_information=[reason])
