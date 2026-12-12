from typing import TypedDict
from uuid import uuid4

from fastapi import Request
from fastapi.responses import JSONResponse


class ProblemIssue(TypedDict):
    field: str
    code: str
    message: str


class Problem(Exception):
    def __init__(self, status: int, code: str, title: str, *, issues: list[ProblemIssue] | None = None):
        super().__init__(title)
        self.status = status
        self.code = code
        self.title = title
        self.issues = issues


def problem_response(request: Request, problem: Problem) -> JSONResponse:
    body = {
        "type": f"urn:devsecops:problem:{problem.code}",
        "title": problem.title,
        "status": problem.status,
        "code": problem.code,
        "correlation_id": getattr(request.state, "request_id", str(uuid4())),
    }
    if problem.issues:
        body["issues"] = problem.issues
    return JSONResponse(body, status_code=problem.status, media_type="application/problem+json")
