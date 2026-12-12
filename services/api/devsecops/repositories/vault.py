"""Write-only envelope encryption and narrow credential operations."""

import base64
import binascii
import hashlib
import hmac
import os
import re
import time
from functools import lru_cache
from secrets import token_bytes
from typing import Literal
from uuid import UUID

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from fastapi import Request
from pydantic import BaseModel, ConfigDict, Field, SecretStr

from ..errors import Problem
from .internal import require_service, service_app

app = service_app("Secrets broker")
KEY_ID = "development-v1"


class Binding(BaseModel):
    model_config = ConfigDict(extra="forbid")
    purpose: Literal["variable", "integration", "webhook", "ai-provider"]
    organization_id: UUID
    subject_id: UUID
    project_id: UUID | None = None
    environment_id: UUID | None = None
    value_id: UUID | None = None

    def associated_data(self) -> bytes:
        return self.model_dump_json().encode()


class Envelope(BaseModel):
    key_id: Literal["development-v1"]
    wrapped_key: str = Field(max_length=150)
    ciphertext: str = Field(max_length=32_000)


class SealItem(BaseModel):
    binding: Binding
    value: SecretStr


class Batch(BaseModel):
    items: list[SealItem] = Field(min_length=1, max_length=80)


class OpenItem(BaseModel):
    binding: Binding
    envelope: Envelope


class Verification(OpenItem):
    provider: Literal["github", "gitlab"]
    body: str = Field(max_length=1_500_000)
    delivery: str = Field(max_length=128)
    signature: str = Field(max_length=512)
    timestamp: str = Field(default="", max_length=32)


@lru_cache
def wrapping_key() -> bytes:
    try:
        key = bytes.fromhex(os.environ["VAULT_MASTER_KEY"])
    except (KeyError, ValueError) as exc:
        raise Problem(503, "vault_key_unavailable", "The vault wrapping key is unavailable.") from exc
    if len(key) != 32:
        raise Problem(503, "vault_key_unavailable", "The vault wrapping key is unavailable.")
    return key


def encode(value: bytes) -> str:
    return base64.b64encode(value).decode("ascii")


def decode(value: str) -> bytes:
    return base64.b64decode(value, validate=True)


def seal(item: SealItem) -> Envelope:
    plaintext = item.value.get_secret_value().encode()
    if len(plaintext) > 16_384:
        raise Problem(422, "secret_too_large", "The submitted value exceeds its size limit.")
    key = AESGCM.generate_key(bit_length=256)
    nonce, wrap_nonce = token_bytes(12), token_bytes(12)
    aad = item.binding.associated_data()
    wrapped = AESGCM(wrapping_key()).encrypt(wrap_nonce, key, b"key:" + aad)
    ciphertext = AESGCM(key).encrypt(nonce, plaintext, b"value:" + aad)
    return Envelope(key_id=KEY_ID, wrapped_key=encode(wrap_nonce + wrapped),
                    ciphertext=encode(nonce + ciphertext))


def unseal(item: OpenItem) -> bytes:
    aad = item.binding.associated_data()
    try:
        wrapped = decode(item.envelope.wrapped_key)
        ciphertext = decode(item.envelope.ciphertext)
        key = AESGCM(wrapping_key()).decrypt(wrapped[:12], wrapped[12:], b"key:" + aad)
        return AESGCM(key).decrypt(ciphertext[:12], ciphertext[12:], b"value:" + aad)
    except (ValueError, InvalidTag) as exc:
        raise Problem(422, "secret_integrity_error", "The encrypted value could not be authenticated.") from exc


def webhook_valid(provider: str, key: bytes, body: bytes, delivery: str, timestamp: str, signature: str) -> bool:
    if provider == "github":
        expected = b"sha256=" + hmac.new(key, body, hashlib.sha256).hexdigest().encode()
        return hmac.compare_digest(expected, signature.encode())
    if not re.fullmatch(r"[0-9]{1,12}", timestamp) or abs(time.time() - int(timestamp)) > 300:
        return False
    expected = ("v1," + encode(hmac.new(
        key, f"{delivery}.{timestamp}.".encode() + body, hashlib.sha256,
    ).digest())).encode()
    return any(hmac.compare_digest(expected, item.encode()) for item in signature.split())


@app.get("/health")
def health():
    wrapping_key()
    return {"status": "available"}


@app.post("/v1/seal")
def seal_batch(body: Batch, request: Request):
    require_service(request)
    return {"items": [seal(item).model_dump() for item in body.items]}


@app.post("/v1/source-credential")
def source_credential(body: OpenItem, request: Request):
    require_service(request, "SOURCE_VAULT_TOKEN")
    if body.binding.purpose != "integration":
        raise Problem(403, "secret_purpose_denied", "This workload cannot redeem that purpose.")
    return {"value": unseal(body).decode()}


@app.post("/v1/verify-webhook")
def verify_webhook(body: Verification, request: Request):
    require_service(request)
    if body.binding.purpose != "webhook":
        raise Problem(403, "secret_purpose_denied", "This workload cannot redeem that purpose.")
    try:
        payload = decode(body.body)
    except binascii.Error as exc:
        raise Problem(422, "invalid_webhook_message", "The webhook message is invalid.") from exc
    secret = unseal(body)
    if body.provider == "gitlab":
        secret = decode(secret.decode().removeprefix("whsec_"))
    return {"valid": webhook_valid(body.provider, secret, payload, body.delivery, body.timestamp, body.signature)}


@app.post("/v1/source-webhook-key")
def source_webhook_key(body: OpenItem, request: Request):
    require_service(request, "SOURCE_VAULT_TOKEN")
    if body.binding.purpose != "webhook":
        raise Problem(403, "secret_purpose_denied", "This workload cannot redeem that purpose.")
    return {"value": unseal(body).decode()}


class ExecutionValues(BaseModel):
    model_config = ConfigDict(extra="forbid")
    items: list[OpenItem] = Field(min_length=1, max_length=80)


@app.post("/v1/execution-values")
def execution_values(body: ExecutionValues, request: Request):
    require_service(request, "EXECUTION_VAULT_TOKEN")
    if any(item.binding.purpose != "variable" or not item.binding.project_id
           or not item.binding.environment_id or not item.binding.value_id for item in body.items):
        raise Problem(403, "secret_purpose_denied", "This workload may only redeem scoped execution values.")
    return {"values": [unseal(item).decode() for item in body.items]}


@app.post("/v1/ai-provider-key")
def ai_provider_key(body: OpenItem, request: Request):
    require_service(request, "AI_VAULT_TOKEN")
    if body.binding.purpose != "ai-provider" or body.binding.project_id or body.binding.environment_id:
        raise Problem(403, "secret_purpose_denied", "This workload may redeem only a scoped organization model key.")
    return {"value": unseal(body).decode()}


class GitHubValue(OpenItem):
    public_key: str | None = Field(default=None, max_length=80)


@app.post("/v1/github-variable")
def github_variable(body: GitHubValue, request: Request):
    require_service(request, "SOURCE_VAULT_TOKEN")
    binding = body.binding
    if binding.purpose != "variable" or not (binding.project_id and binding.environment_id and binding.value_id):
        raise Problem(403, "secret_purpose_denied", "A scoped variable version is required.")
    plaintext = unseal(body)
    if body.public_key is None:
        return {"value": plaintext.decode()}
    try:
        from nacl.public import PublicKey, SealedBox

        return {"encrypted_value": encode(SealedBox(PublicKey(decode(body.public_key))).encrypt(plaintext))}
    except ImportError as exc:
        raise Problem(503, "github_encryption_unavailable", "The vault GitHub encryption adapter is unavailable.") from exc
    except (TypeError, ValueError) as exc:
        raise Problem(502, "github_public_key_invalid", "GitHub did not provide a valid secret encryption key.") from exc
