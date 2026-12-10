"""Stateless MCP Streamable HTTP transport using the same authorized tool registry."""

from uuid import UUID

from fastapi import Request, Response
from pydantic import TypeAdapter, ValidationError

from ..errors import Problem
from ..repositories.project_scope import ScopedProject
from ..security import DB, Principal
from ..workspaces import BUILDERS, Scope, audit, require_role
from .api import project
from .evidence import TOOLS, execute
from .queue import evidence_scope

PROTOCOL = "2025-11-25"
SUPPORTED = {PROTOCOL, "2025-06-18"}
UUID_VALUE = TypeAdapter(UUID | None)


def failure(identity, code, message):
    return {"jsonrpc": "2.0", "id": identity, "error": {"code": code, "message": message}}


@project.post("/mcp")
async def handler(request: Request, db: DB, actor: Principal, scope: Scope, target: ScopedProject,
                  run_id: UUID | None = None, finding_id: UUID | None = None):
    require_role(scope, BUILDERS)
    accepts = request.headers.get("Accept", "")
    if "application/json" not in accepts or "text/event-stream" not in accepts:
        return Response(status_code=406)
    protocol = request.headers.get("MCP-Protocol-Version")
    if protocol and protocol not in SUPPORTED:
        return Response(status_code=400)
    buffer = bytearray()
    async for chunk in request.stream():
        buffer.extend(chunk)
        if len(buffer) > 8000:
            return Response(status_code=413)
    import json

    try:
        body = json.loads(buffer)
    except ValueError:
        return failure(None, -32700, "Invalid JSON")
    if not isinstance(body, dict) or body.get("jsonrpc") != "2.0" or not isinstance(body.get("method"), str):
        return failure(None, -32600, "Invalid request")
    method, identity = body["method"], body.get("id")
    params = body.get("params", {})
    if not isinstance(identity, (int, str, type(None))) or isinstance(identity, bool):
        return failure(None, -32600, "Invalid request identifier")
    if "id" not in body:
        return Response(status_code=202)
    if not isinstance(params, dict):
        return failure(identity, -32602, "Invalid arguments")
    match method:
        case "initialize":
            version = params.get("protocolVersion")
            result = {"protocolVersion": version if version in SUPPORTED else PROTOCOL,
                      "capabilities": {"tools": {}}, "serverInfo": {"name": "devsecops-evidence", "version": "1.0.0"}}
        case "ping":
            result = {}
        case "tools/list":
            result = {"tools": [tool.schema(name) for name, tool in TOOLS.items()]}
        case "tools/call":
            name = params.get("name")
            arguments = params.get("arguments", {})
            if not isinstance(name, str) or not isinstance(arguments, dict):
                return failure(identity, -32602, "Invalid tool arguments")
            label = name if name in TOOLS else "denied"
            audit(db, scope.id, actor, "ai.mcp_tool_called", label, project_id=target.id)
            try:
                bound = evidence_scope(db, target, UUID_VALUE.validate_python(run_id), UUID_VALUE.validate_python(finding_id))
                answer = execute(bound, name, arguments, tuple(TOOLS))
                data = answer.model_dump(mode="json")
                result = {"content": [{"type": "text", "text": json.dumps(data)}], "structuredContent": data}
            except (Problem, ValidationError):
                result = {"content": [{"type": "text", "text": "Tool access or input was rejected."}], "isError": True}
        case _:
            return failure(identity, -32601, "Method not found")
    return {"jsonrpc": "2.0", "id": identity, "result": result}
