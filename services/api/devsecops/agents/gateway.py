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
local_inference = asyncio.Lock()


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
    if not body.credential:
        return None
    subject = body.credential.get("subject_id", str(body.organization_id))
    envelope = body.credential.get("envelope", body.credential)
    secret = await asyncio.to_thread(call, "vault", "/v1/ai-provider-key", {
        "binding": {"purpose": "ai-provider", "organization_id": str(body.organization_id),
                    "subject_id": subject},
        "envelope": envelope,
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


async def infer(body: Generate):
    key = await key_for(body)
    if body.profile.provider == "ollama":
        # The private Ollama instance has one inference slot. Start the provider
        # timeout only once that slot is available.
        async with local_inference:
            return await complete(body.profile, key, body.instruction, body.data, body.output_schema)
    return await complete(body.profile, key, body.instruction, body.data, body.output_schema)


@app.post("/v1/generate")
async def generate(body: Generate, request: Request):
    require_service(request, "AI_GATEWAY_TOKEN")
    if not body.profile.enabled or len(body.data) > body.profile.context_chars or len(json.dumps(body.output_schema)) > 12000:
        raise Problem(422, "model_request_denied", "The inference request is outside the configured limits.")
    if redact(body.data) != body.data:
        raise Problem(422, "sensitive_model_input", "The inference context contains a restricted value.")
    operation = asyncio.create_task(infer(body))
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
    if local_inference.locked():
        raise Problem(503, "embedding_busy", "The local model is processing another request.")
    try:
        async with local_inference:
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


@app.post("/v1/discover-models")
async def discover_models(body: Configured, request: Request):
    require_service(request, "AI_GATEWAY_TOKEN")
    try:
        key = await key_for(body)
        models = await discover(body.profile, key)
        return {"status": "available", "connection_verified": True, "models": models, "reason": None}
    except ProviderError as error:
        return {"status": "unavailable", "connection_verified": False, "models": [], "reason": str(error)}


@app.post("/v1/probe-model")
async def probe_model(body: Configured, request: Request):
    require_service(request, "AI_GATEWAY_TOKEN")
    key = await key_for(body)
    models = []
    connection_verified = False
    try:
        models = await discover(body.profile, key)
        connection_verified = True
    except ProviderError:
        pass
    try:
        schema = {"type": "object", "required": ["ready"], "properties": {"ready": {"type": "boolean"}}}
        result = await complete(body.profile, key, "Return the requested JSON object.", 'Return {"ready": true}.', schema)
        if json.loads(result.content) != {"ready": True}:
            raise ProviderError("provider_structured_response_invalid")
        caps = ["structured-json", "streaming", "tool-calling"]
        if body.profile.provider in {"ollama", "openai", "compatible", "azure-openai", "lm-studio"}:
            caps.append("embeddings")
        return {
            "status": "available", "reason": None, "models": models, "capabilities": caps,
            "verification": {"adapter_implemented": True, "connection_verified": connection_verified,
                             "model_execution_verified": True},
        }
    except (ProviderError, json.JSONDecodeError) as error:
        return {
            "status": "unavailable",
            "reason": str(error) if isinstance(error, ProviderError) else "provider_structured_response_invalid",
            "models": models, "capabilities": [],
            "verification": {"adapter_implemented": True, "connection_verified": connection_verified,
                             "model_execution_verified": False},
        }


class ConfiguredEmbedding(Configured):
    texts: list[str] = Field(min_length=1, max_length=16)
    dimensions: int | None = Field(default=None, ge=1, le=4096)


@app.post("/v1/embed-model")
async def embed_model(body: ConfiguredEmbedding, request: Request):
    require_service(request, "AI_GATEWAY_TOKEN")
    if not body.profile.enabled or any(len(value) > 1600 or redact(value) != value for value in body.texts):
        raise Problem(422, "invalid_embedding_input", "The embedding request is outside the configured limits.")
    try:
        key = await key_for(body)
        if body.profile.provider == "ollama":
            async with local_inference:
                response = await json_request(body.profile, key, "/api/embed", {"model": body.profile.model,
                                               "input": body.texts, "truncate": True})
            vectors = response["embeddings"]
        elif body.profile.provider in {"openai", "compatible", "azure-openai", "lm-studio"}:
            response = await json_request(body.profile, key, "/embeddings", {"model": body.profile.model,
                                          "input": body.texts, "encoding_format": "float"})
            items = sorted(response["data"], key=lambda item: item["index"])
            if [item["index"] for item in items] != list(range(len(body.texts))):
                raise ValueError("invalid embedding index")
            vectors = [item["embedding"] for item in items]
        else:
            raise ValueError("unsupported embedding service")
        size = len(vectors[0])
        if (not 0 < size <= 4096 or body.dimensions and body.dimensions != size or len(vectors) != len(body.texts)
                or any(not isinstance(row, list) or len(row) != size or
                       not all(type(value) in (int, float) and math.isfinite(value) for value in row) for row in vectors)):
            raise ValueError("invalid vector")
        return {"vectors": vectors, "dimensions": size}
    except (ValueError, TypeError, KeyError, IndexError, OverflowError):
        raise Problem(502, "embedding_unavailable", "The configured embedding provider did not return valid vectors.") from None
