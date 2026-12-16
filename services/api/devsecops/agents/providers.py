"""Fixed protocol adapters. Model context never controls an outbound destination."""

import asyncio
import ipaddress
import json
import os
import socket
from contextlib import asynccontextmanager
from urllib.parse import urlsplit

import httpx

from .contracts import LOCAL_PROVIDERS, ModelAnswer, Profile, Usage, identifier

DEFAULT_ENDPOINT = {
    "ollama": "http://ollama:11434", "openai": "https://api.openai.com/v1",
    "gemini": "https://generativelanguage.googleapis.com/v1beta", "anthropic": "https://api.anthropic.com/v1",
    "deepseek": "https://api.deepseek.com/v1", "groq": "https://api.groq.com/openai/v1",
    "openrouter": "https://openrouter.ai/api/v1", "lm-studio": "", "azure-openai": "", "compatible": "",
}
LIMIT = 256_000
DISCOVERY_LIMIT = 8 * 1024 * 1024
EMBEDDING_MODEL = "all-minilm"


class ProviderError(ValueError):
    pass


def allowed_origins(setting):
    return {value.strip().rstrip("/") for value in os.getenv(setting, "").split(",") if value.strip()}


def origin_of(url):
    return f"{url.scheme}://{url.netloc}"


def local_origins():
    return allowed_origins("AI_LOCAL_MODEL_ORIGINS") | {os.getenv("AI_OLLAMA_ORIGIN", "http://ollama:11434").rstrip("/")}


def endpoint(profile: Profile) -> str:
    if profile.provider in LOCAL_PROVIDERS and profile.connection_mode in {"private_network", "remote_tunnel"} and not profile.endpoint:
        raise ProviderError("provider_endpoint_denied")
    value = (profile.endpoint or (os.getenv("AI_OLLAMA_ORIGIN", DEFAULT_ENDPOINT["ollama"])
             if profile.provider == "ollama" else DEFAULT_ENDPOINT[profile.provider])).rstrip("/")
    try:
        url = urlsplit(value)
        origin = origin_of(url)
        if (not url.hostname or url.username or url.password or url.query or url.fragment
                or url.port not in {None, 443, 11434, 1234, 8080, 8443}
                or any(part in {".", ".."} for part in url.path.split("/"))
                or any(c in value for c in "\\%\n\r\t ")):
            raise ValueError
        if profile.provider in LOCAL_PROVIDERS:
            if (url.scheme not in {"http", "https"} or origin not in local_origins()
                    or profile.provider == "ollama" and url.path or profile.provider == "lm-studio" and url.path != "/v1"):
                raise ValueError
        elif profile.provider in {"compatible", "azure-openai"}:
            private = profile.provider == "compatible" and origin in local_origins()
            if (not private and (url.scheme != "https" or origin not in allowed_origins("AI_APPROVED_ORIGINS"))
                    or private and url.scheme not in {"http", "https"}):
                raise ValueError
            if profile.provider == "azure-openai" and url.path != "/openai/v1":
                raise ValueError
        elif value != DEFAULT_ENDPOINT[profile.provider]:
            raise ValueError
    except ValueError as exc:
        raise ProviderError("provider_endpoint_denied") from exc
    return value


def approved_address(address, local):
    ip = ipaddress.ip_address(address)
    if ip.version == 6 and ip.ipv4_mapped:
        ip = ip.ipv4_mapped
    if ip.is_link_local or ip.is_multicast or ip.is_unspecified or ip.is_reserved or str(ip) in {
        "100.100.100.200", "168.63.129.16", "fd00:ec2::254", "fd20:ce::254",
    }:
        return False
    return ip.is_global or local and (ip.is_private or ip.is_loopback)


def headers(profile: Profile, key: str | None) -> dict:
    if not key and profile.provider not in LOCAL_PROVIDERS | {"compatible"}:
        raise ProviderError("provider_key_missing")
    if not key:
        return {}
    if profile.provider == "anthropic":
        return {"x-api-key": key, "anthropic-version": "2023-06-01"}
    if profile.provider == "gemini":
        return {"x-goog-api-key": key}
    if profile.provider == "azure-openai":
        return {"api-key": key}
    return {"Authorization": "Bearer " + key}


def request_body(profile: Profile, system: str, data: str, schema: dict) -> tuple[str, dict]:
    messages = [{"role": "system", "content": system}, {"role": "user", "content": data}]
    if profile.provider == "ollama":
        return "/api/chat", {"model": profile.model, "messages": messages, "stream": True, "format": schema,
                             "options": {"num_predict": profile.output_tokens, "temperature": profile.temperature}}
    messages[0]["content"] += "\nReturn JSON for this schema:\n" + json.dumps(schema, separators=(",", ":"))
    if profile.provider == "anthropic":
        return "/messages", {"model": profile.model, "system": messages[0]["content"], "messages": messages[1:],
                             "max_tokens": profile.output_tokens, "stream": True, "temperature": profile.temperature}
    if profile.provider == "gemini":
        model = profile.model.removeprefix("models/")
        if "/" in model or model in {".", ".."}:
            raise ProviderError("provider_model_denied")
        return f"/models/{model}:streamGenerateContent?alt=sse", {
            "systemInstruction": {"parts": [{"text": messages[0]["content"]}]},
            "contents": [{"role": "user", "parts": [{"text": data}]}],
            "generationConfig": {"responseMimeType": "application/json", "maxOutputTokens": profile.output_tokens,
                                 "temperature": profile.temperature},
        }
    limit_field = "max_completion_tokens" if profile.provider in {"openai", "azure-openai", "groq"} else "max_tokens"
    return "/chat/completions", {"model": profile.model, "messages": messages, "stream": True,
                                 "response_format": {"type": "json_object"},
                                 "stream_options": {"include_usage": True}, limit_field: profile.output_tokens,
                                 **({"temperature": profile.temperature} if profile.temperature else {})}


def parse_delta(provider: str, packet: dict) -> tuple[str, int | None, int | None]:
    if packet.get("error") or packet.get("type") == "error":
        raise ProviderError("provider_response_error")
    if provider == "ollama":
        return (packet.get("message", {}).get("content", ""), packet.get("prompt_eval_count"), packet.get("eval_count"))
    if provider == "anthropic":
        usage = packet.get("message", {}).get("usage", {}) | packet.get("usage", {})
        return packet.get("delta", {}).get("text", ""), usage.get("input_tokens"), usage.get("output_tokens")
    if provider == "gemini":
        candidates = packet.get("candidates") or [{}]
        usage = packet.get("usageMetadata", {})
        parts = candidates[0].get("content", {}).get("parts", [])
        return ("".join(item.get("text", "") for item in parts if not item.get("thought")),
                usage.get("promptTokenCount"), usage.get("candidatesTokenCount"))
    candidates = packet.get("choices") or [{}]
    usage = packet.get("usage") or {}
    return candidates[0].get("delta", {}).get("content") or "", usage.get("prompt_tokens"), usage.get("completion_tokens")


@asynccontextmanager
async def client(profile: Profile):
    target = httpx.URL(endpoint(profile))
    local = origin_of(urlsplit(str(target))) in local_origins()
    answers = await asyncio.get_running_loop().getaddrinfo(target.host, target.port, type=socket.SOCK_STREAM)
    addresses = list(dict.fromkeys(entry[4][0] for entry in answers))
    if not addresses or any(not approved_address(address, local) for address in addresses):
        raise ProviderError("provider_network_denied")
    # Use the checked address for the connection. Preserve the original HTTP host, base path, and TLS identity.
    base = target.copy_with(host=addresses[0], path=target.path.rstrip("/") + "/")
    async with httpx.AsyncClient(base_url=base, timeout=profile.timeout_seconds,
                                 headers={"Host": target.netloc.decode()}, follow_redirects=False, trust_env=False) as session:
        yield session, {"sni_hostname": target.host}


def verify_status(response: httpx.Response) -> None:
    if response.status_code == 429:
        raise ProviderError("provider_rate_limited")
    if response.status_code in {401, 403}:
        raise ProviderError("provider_credentials_rejected")
    if not response.is_success:
        raise ProviderError("provider_unavailable")


async def complete(profile: Profile, key: str | None, system: str, data: str, schema: dict) -> ModelAnswer:
    path, body = request_body(profile, system, data, schema)
    size = input_tokens = output_tokens = 0
    result = []
    finished = False
    try:
        async with asyncio.timeout(profile.timeout_seconds), client(profile) as (session, tls):
            async with session.stream("POST", path.lstrip("/"), json=body, headers=headers(profile, key), extensions=tls) as response:
                verify_status(response)
                pending = b""
                async for chunk in response.aiter_bytes():
                    size += len(chunk)
                    if size > LIMIT:
                        raise ProviderError("provider_response_too_large")
                    lines = (pending + chunk).split(b"\n")
                    pending = lines.pop()
                    for line in lines:
                        packet = line.removeprefix(b"data:").strip()
                        if not packet or not packet.startswith(b"{"):
                            continue
                        entry = json.loads(packet)
                        finished |= entry.get("done") is True
                        delta, incoming, outgoing = parse_delta(profile.provider, entry)
                        result.append(delta)
                        input_tokens = incoming if incoming is not None else input_tokens
                        output_tokens = outgoing if outgoing is not None else output_tokens
        if not any(result) or profile.provider == "ollama" and not finished:
            raise ProviderError("provider_response_incomplete")
        return ModelAnswer(content="".join(result), usage=Usage(input_tokens=input_tokens, output_tokens=output_tokens))
    except (TimeoutError, httpx.TimeoutException) as exc:
        raise ProviderError("provider_timeout") from exc
    except (OSError, httpx.RequestError) as exc:
        raise ProviderError("provider_unavailable") from exc
    except (json.JSONDecodeError, KeyError, TypeError, AttributeError) as exc:
        raise ProviderError("provider_response_invalid") from exc


async def json_request(profile: Profile, key: str | None, path: str, body: dict | None = None, *, limit: int = LIMIT) -> dict:
    try:
        async with asyncio.timeout(profile.timeout_seconds), client(profile) as (session, tls):
            async with session.stream("POST" if body else "GET", path.lstrip("/"), json=body, headers=headers(profile, key), extensions=tls) as response:
                verify_status(response)
                data = bytearray()
                async for chunk in response.aiter_bytes():
                    data.extend(chunk)
                    if len(data) > limit:
                        raise ProviderError("provider_response_too_large")
                return json.loads(data)
    except (TimeoutError, httpx.TimeoutException) as exc:
        raise ProviderError("provider_timeout") from exc
    except (OSError, httpx.RequestError, ValueError) as exc:
        if isinstance(exc, ProviderError):
            raise
        raise ProviderError("provider_unavailable") from exc


async def discover(profile: Profile, key: str | None) -> list[str]:
    if profile.provider == "openrouter":
        await json_request(profile, key, "/auth/key")
        path = "/models/user"
    else:
        path = "/api/tags" if profile.provider == "ollama" else "/models"
    result = await json_request(profile, key, path, limit=DISCOVERY_LIMIT)
    models = result.get("models", result.get("data", []))
    if not isinstance(models, list):
        raise ProviderError("provider_response_invalid")
    return sorted({safe for item in models[:300] if isinstance(item, dict)
                   and (safe := identifier(item.get("name", item.get("id"))))})[:80]
