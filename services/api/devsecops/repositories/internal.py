import os
from hmac import compare_digest
from typing import Literal

import httpx
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError

from ..errors import Problem, problem_response

Service = Literal["vault", "source", "ai_gateway", "remediation_writer"]


def service_app(name: str) -> FastAPI:
    app = FastAPI(title=name, docs_url=None, redoc_url=None, openapi_url=None)

    @app.exception_handler(Problem)
    async def on_problem(request: Request, exc: Problem):
        return problem_response(request, exc)

    @app.exception_handler(RequestValidationError)
    async def invalid_request(request: Request, exc: RequestValidationError):
        return problem_response(request, Problem(422, "service_input_invalid", "The internal request is invalid."))

    return app


def require_service(request: Request, identity: str = "INTERNAL_TOKEN") -> None:
    supplied = request.headers.get("X-Service-Token", "").encode()
    expected = os.environ.get(identity, "").encode()
    if len(expected) < 32 or not compare_digest(supplied, expected):
        raise Problem(403, "service_unauthorized", "Unauthorized internal request.")


def call(service: Service, path: str, body: dict, *, identity: str = "INTERNAL_TOKEN") -> dict:
    address = os.environ.get(f"{service.upper()}_URL")
    token = os.environ.get(identity)
    if not address or not token:
        raise Problem(503, "service_unavailable", f"The {service} service is unavailable.")
    try:
        response = httpx.post(address + path, json=body, headers={"X-Service-Token": token}, timeout=52)
    except httpx.RequestError as exc:
        raise Problem(503, "service_unavailable", f"The {service} service is unavailable.") from exc
    if response.is_error:
        try:
            error = response.json()
            if isinstance(error.get("code"), str):
                raise Problem(response.status_code, error["code"], error["title"])
        except ValueError:
            pass
        raise Problem(502, "service_error", f"The {service} service could not complete the request.")
    return response.json()
