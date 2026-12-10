"""Private inference service. Only this service can redeem AI provider keys."""

import asyncio
import json
import math
from contextlib import suppress
from uuid import UUID

from fastapi import Request
from pydantic import Field

from ..errors import Problem
from ..repositories.internal import call, require_service, service_app
from .contracts import Contract, Profile, redact
from .providers import EMBEDDING_MODEL, ProviderError, complete, discover, json_request

app = service_app("DevSecOps model gateway")


class Configured(Contract):
    organization_id: UUID
    profile: Profile
    credential: dict | None = None


class Generate(Configured):
    instruction: str = Field(max_length=4000)
    data: str = Field(max_length=16000)
    schema_version: str = Field(pattern=r"^1$")
    output_schema: dict


class Embedding(Contract):
    texts: list[str] = Field(min_length=1, max_length=16)


async def key_for(body: Configured) -> str | None:
    if not body.credential or body.profile.provider == "ollama":
        return None
    secret = await asyncio.to_thread(call, "vault", "/v1/ai-provider-key", {
        "binding": {"purpose": "ai-provider", "organization_id": str(body.organization_id),
                    "subject_id": str(body.organization_id)},
        "envelope": body.credential,
    }, identity="AI_VAULT_TOKEN")
    return secret["value"]


@app.get("/health")
def health():
    return {"status": "available"}


async def watch_disconnect(request: Request, operation: asyncio.Task):
    while not operation.done():
        if await request.is_disconnected():
            operation.cancel()
            return
        await asyncio.sleep(.25)


@app.post("/v1/generate")
async def generate(body: Generate, request: Request):
    require_service(request, "AI_GATEWAY_TOKEN")
    if not body.profile.enabled or len(body.data) > body.profile.context_chars or len(json.dumps(body.output_schema)) > 12000:
        raise Problem(422, "model_request_denied", "The inference request is outside the configured limits.")
    if redact(body.data) != body.data:
        raise Problem(422, "sensitive_model_input", "The inference context contains a restricted value.")
    operation = asyncio.create_task(complete(body.profile, await key_for(body), body.instruction, body.data, body.output_schema))
    watcher = asyncio.create_task(watch_disconnect(request, operation))
    try:
        return await operation
    except ProviderError as error:
        raise Problem(429 if str(error) == "provider_rate_limited" else 502, str(error),
                      "The configured model could not complete the request.") from None
    finally:
        watcher.cancel()
        with suppress(asyncio.CancelledError):
            await watcher


@app.post("/v1/probe")
async def probe(body: Configured, request: Request):
    require_service(request, "AI_GATEWAY_TOKEN")
    try:
        key = await key_for(body)
        models = await discover(body.profile, key)
        if body.profile.provider == "ollama" and not any(
            name == body.profile.model or name == body.profile.model + ":latest" for name in models
        ):
            return {"status": "blocked", "reason": "model_not_installed", "models": models}
        return {"status": "available", "reason": None, "models": models}
    except ProviderError as error:
        return {"status": "unavailable", "reason": str(error), "models": []}


@app.post("/v1/embed")
async def embed(body: Embedding, request: Request):
    require_service(request, "AI_GATEWAY_TOKEN")
    if any(len(value) > 1600 or redact(value) != value for value in body.texts):
        raise Problem(422, "invalid_embedding_input", "The embedding context is outside the configured limits.")
    try:
        data = await json_request(Profile(timeout_seconds=20), None, "/api/embed",
                                  {"model": EMBEDDING_MODEL, "input": body.texts, "truncate": True})
        vectors = data["embeddings"]
        if len(vectors) != len(body.texts) or any(
            len(row) != 384 or not all(isinstance(v, int | float) and math.isfinite(v) for v in row) for row in vectors
        ):
            raise ValueError("Invalid embedding dimensions.")
        return {"model": EMBEDDING_MODEL, "vectors": vectors}
    except (ValueError, TypeError, KeyError):
        raise Problem(503, "embedding_unavailable", "The local embedding model is unavailable.") from None
