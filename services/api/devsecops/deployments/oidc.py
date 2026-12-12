"""GitHub Actions OIDC identity verification for backend-enforced deployment authorization."""

import base64
import json
import os
import time

import httpx
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import padding, rsa

from ..errors import Problem
from ..pipelines.github_workflow import WORKFLOW_PATH

GITHUB_OIDC_ISSUER = "https://token.actions.githubusercontent.com"
GITHUB_JWKS_URL = "https://token.actions.githubusercontent.com/.well-known/jwks"
_JWKS_CACHE: dict[str, object] = {"expires_at": 0.0, "keys": []}


def _b64url_decode(segment: str) -> bytes:
    pad = "=" * (-len(segment) % 4)
    return base64.urlsafe_b64decode(segment + pad)


def _b64url_int(segment: str) -> int:
    return int.from_bytes(_b64url_decode(segment), "big")


def fetch_github_jwks() -> list[dict]:
    now_ts = time.time()
    if _JWKS_CACHE["expires_at"] > now_ts and _JWKS_CACHE["keys"]:
        return list(_JWKS_CACHE["keys"])
    with httpx.Client(timeout=6, follow_redirects=False, trust_env=False) as client:
        response = client.get(GITHUB_JWKS_URL)
        if response.status_code != 200:
            raise Problem(503, "oidc_jwks_unavailable", "Unable to retrieve GitHub Actions OIDC signing keys.")
        keys = response.json().get("keys")
        if not isinstance(keys, list) or not keys:
            raise Problem(503, "oidc_jwks_unavailable", "GitHub Actions OIDC signing keys are unavailable.")
    _JWKS_CACHE["keys"] = keys
    _JWKS_CACHE["expires_at"] = now_ts + 300
    return keys


def expected_audience() -> str:
    return (os.getenv("GITHUB_OIDC_AUDIENCE") or os.getenv("PUBLIC_ORIGIN") or "https://localhost:8443").rstrip("/")


def verify_github_oidc(token: str, *, expected_claims: dict, jwks: list[dict] | None = None) -> dict:
    parts = token.split(".")
    if len(parts) != 3 or any(not p for p in parts):
        raise Problem(401, "oidc_token_invalid", "Malformed GitHub OIDC token.")
    try:
        header = json.loads(_b64url_decode(parts[0]))
        claims = json.loads(_b64url_decode(parts[1]))
        signature = _b64url_decode(parts[2])
    except (ValueError, UnicodeDecodeError) as exc:
        raise Problem(401, "oidc_token_invalid", "Malformed GitHub OIDC token.") from exc
    if header.get("alg") != "RS256" or not isinstance(header.get("kid"), str):
        raise Problem(401, "oidc_token_invalid", "Unsupported OIDC token algorithm or key identifier.")
    keys = jwks if jwks is not None else fetch_github_jwks()
    jwk = next((item for item in keys if item.get("kid") == header["kid"] and item.get("kty") == "RSA"), None)
    if not jwk or not jwk.get("n") or not jwk.get("e"):
        raise Problem(401, "oidc_key_unknown", "GitHub OIDC signing key could not be matched.")
    try:
        public_key = rsa.RSAPublicNumbers(_b64url_int(jwk["e"]), _b64url_int(jwk["n"])).public_key()
        public_key.verify(signature, f"{parts[0]}.{parts[1]}".encode("ascii"), padding.PKCS1v15(), hashes.SHA256())
    except (InvalidSignature, ValueError) as exc:
        raise Problem(401, "oidc_signature_invalid", "GitHub OIDC token signature could not be verified.") from exc

    now_ts = int(time.time())
    if claims.get("iss") != GITHUB_OIDC_ISSUER:
        raise Problem(403, "oidc_issuer_denied", "Untrusted OIDC token issuer.")
    aud = claims.get("aud")
    wanted_aud = expected_audience()
    if (isinstance(aud, str) and aud.rstrip("/") != wanted_aud) or (
        isinstance(aud, list) and wanted_aud not in [str(x).rstrip("/") for x in aud]
    ) or not isinstance(aud, (str, list)):
        raise Problem(403, "oidc_audience_denied", "OIDC token audience does not match this platform.")
    exp = claims.get("exp")
    nbf = claims.get("nbf")
    if not isinstance(exp, (int, float)) or exp <= now_ts:
        raise Problem(401, "oidc_token_expired", "GitHub OIDC token has expired.")
    if nbf is not None and (not isinstance(nbf, (int, float)) or nbf > now_ts + 30):
        raise Problem(401, "oidc_token_not_yet_valid", "GitHub OIDC token is not yet valid.")
    jti = claims.get("jti")
    if not isinstance(jti, str) or not 8 <= len(jti) <= 128:
        raise Problem(403, "oidc_jti_required", "OIDC token requires a unique jti for replay protection.")

    # Verify workflow, repository, commit, run, attempt, branch, and environment bindings
    repo_name = expected_claims["repository"]
    checks = (
        str(claims.get("repository", "")) == repo_name,
        str(claims.get("repository_id", "")) == str(expected_claims["external_repository_id"]),
        str(claims.get("sha", "")) == expected_claims["commit_sha"],
        str(claims.get("run_id", "")) == str(expected_claims["provider_run_id"]),
        str(claims.get("run_attempt", "")) == str(expected_claims["provider_attempt"]),
        str(claims.get("environment", "")) == expected_claims["environment"],
        str(claims.get("ref", "")) == f"refs/heads/{expected_claims['branch']}",
        str(claims.get("job_workflow_ref", "")).startswith(f"{repo_name}/{WORKFLOW_PATH}@"),
    )
    if not all(checks):
        raise Problem(403, "oidc_claims_mismatch", "GitHub OIDC claims do not match the approved deployment binding.")
    return claims
