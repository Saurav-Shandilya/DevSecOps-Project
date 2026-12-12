import logging
from uuid import uuid4

from fastapi import FastAPI, Request, Response
from fastapi.exceptions import RequestValidationError
from redis.exceptions import RedisError
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from .agents import api as agents
from .agents import catalog as ai_catalog
from .agents import mcp as agent_mcp  # noqa: F401
from .db import engine
from .deployments import api as deployments
from .errors import Problem, problem_response
from .pipelines import api as pipelines
from .pipelines import github_api
from .releases import api as releases
from .remediation import api as remediation
from .repositories import connections, onboarding, variables, webhooks
from .routes import auth, organizations
from .scanning import api as scanning
from .schemas import Health
from .security import cache

SCHEMA_VERSION = "20261210_15"
logger = logging.getLogger(__name__)
app = FastAPI(title="DevSecOps Control Plane", version="0.1.0", docs_url=None, redoc_url=None,
              openapi_url="/api/v1/openapi.json")
api_prefix = "/api/v1"
app.include_router(auth.router, prefix=api_prefix)
app.include_router(organizations.router, prefix=api_prefix)
app.include_router(organizations.scoped, prefix=api_prefix)
for route in (connections.router, onboarding.org_router, onboarding.router, variables.router,
              webhooks.router, webhooks.ingress, pipelines.router, pipelines.workspace, github_api.router, scanning.workspace, scanning.project,
              agents.workspace, agents.project, ai_catalog.workspace, ai_catalog.project, remediation.workspace, remediation.project,
              releases.workspace_routes, releases.project_routes, deployments.workspace_routes,
              deployments.project_routes, deployments.github_routes):
    app.include_router(route, prefix=api_prefix)


@app.middleware("http")
async def headers(request: Request, call_next):
    request.state.request_id = str(uuid4())
    response = await call_next(request)
    response.headers["X-Request-ID"] = request.state.request_id
    response.headers["Cache-Control"] = "no-store"
    response.headers["X-Content-Type-Options"] = "nosniff"
    return response


@app.exception_handler(Problem)
async def on_problem(request: Request, exc: Problem):
    return problem_response(request, exc)


@app.exception_handler(RequestValidationError)
async def on_validation(request: Request, exc: RequestValidationError):
    issues = [
        {"field": ".".join(map(str, e["loc"])), "code": e["type"],
         "message": "Check the value for this field."}
        for e in exc.errors()
    ]
    return problem_response(request, Problem(422, "invalid_input", "Some fields need attention.", issues=issues))


@app.exception_handler(SQLAlchemyError)
async def on_database_error(request: Request, exc: SQLAlchemyError):
    logger.error("Database operation failed request=%s sqlstate=%s", request.state.request_id,
                 getattr(getattr(exc, "orig", None), "sqlstate", "unknown"))
    return problem_response(request, Problem(503, "database_unavailable", "The database is temporarily unavailable."))


@app.get(f"{api_prefix}/health/live", tags=["Operations"])
def live() -> Health:
    return Health(status="available")


@app.get(f"{api_prefix}/health/ready", tags=["Operations"])
def ready(response: Response) -> Health:
    try:
        with engine().connect() as db:
            version = db.scalar(text("SELECT version_num FROM alembic_version"))
        redis_ready = cache().ping()
    except (SQLAlchemyError, RedisError):
        version, redis_ready = None, False
    if version != SCHEMA_VERSION or not redis_ready:
        response.status_code = 503
        return Health(status="unavailable")
    return Health(status="available")
