"""RFC 9457 Problem Details with the SRS 7.2 error codes only.

FastAPI's default 422 body never leaves the service: request validation failures
become 400 VALIDATION_ERROR with errors[{field, message}]. Unexpected exceptions
become 500 INTERNAL_ERROR with the traceId only (no class names, no stack trace).
"""

from __future__ import annotations

import logging
from datetime import UTC, datetime
from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.context import REQUEST_ID_HEADER, current_request_id

log = logging.getLogger("swiftdrop.assistant.errors")

TYPE_PREFIX = "https://swiftdrop.example/errors/"
PROBLEM_MEDIA_TYPE = "application/problem+json"

# Subset of common-core ErrorCode used by this service (status, title).
ERROR_CODES: dict[str, tuple[int, str]] = {
    "VALIDATION_ERROR": (400, "Validation failed"),
    "ACCESS_DENIED": (403, "Access denied"),
    "NOT_FOUND": (404, "Resource not found"),
    "PAYLOAD_TOO_LARGE": (413, "Payload too large"),
    "INTERNAL_ERROR": (500, "Internal error"),
    "ASSISTANT_UNAVAILABLE": (503, "Assistant unavailable"),
}

# FR-AI-008: the exact wording the widget also shows.
ASSISTANT_UNAVAILABLE_DETAIL = "The assistant is unavailable right now"


class ProblemError(Exception):
    def __init__(self, code: str, detail: str, errors: list[dict[str, str]] | None = None) -> None:
        if code not in ERROR_CODES:
            raise ValueError(f"unknown error code {code}")
        super().__init__(code)
        self.code = code
        self.detail = detail
        self.errors = errors or []


def problem_body(code: str, detail: str, trace_id: str | None, errors: list[dict[str, str]] | None = None) -> dict[str, Any]:
    status, title = ERROR_CODES[code]
    return {
        "type": TYPE_PREFIX + code.lower().replace("_", "-"),
        "title": title,
        "status": status,
        "detail": detail,
        "code": code,
        "traceId": trace_id,
        "timestamp": datetime.now(UTC).isoformat().replace("+00:00", "Z"),
        "errors": errors or [],
    }


def problem_response(code: str, detail: str, errors: list[dict[str, str]] | None = None,
                     trace_id: str | None = None) -> JSONResponse:
    trace_id = trace_id or current_request_id()
    body = problem_body(code, detail, trace_id, errors)
    headers = {"Cache-Control": "no-store"}
    if trace_id:
        headers[REQUEST_ID_HEADER] = trace_id
    return JSONResponse(body, status_code=body["status"], media_type=PROBLEM_MEDIA_TYPE, headers=headers)


def _field_name(loc: tuple[Any, ...]) -> str:
    parts = list(loc)
    if parts and parts[0] in ("body", "query", "header", "path"):
        parts = parts[1:]
    name = ""
    for part in parts:
        if isinstance(part, int):
            name += f"[{part}]"
        else:
            name += ("." if name else "") + str(part)
    return name or "body"


def _message(error: dict[str, Any]) -> str:
    if error.get("type") == "json_invalid":
        return "Malformed JSON"
    if error.get("type") == "extra_forbidden":
        return "Unknown property"
    msg = str(error.get("msg", "Invalid value"))
    # Pydantic prefixes custom validator messages; the input value is never echoed.
    return msg.removeprefix("Value error, ")


def validation_errors(exc: RequestValidationError) -> list[dict[str, str]]:
    return [{"field": _field_name(tuple(err.get("loc", ()))), "message": _message(err)} for err in exc.errors()]


def install_exception_handlers(app: FastAPI) -> None:
    @app.exception_handler(ProblemError)
    async def _problem(_: Request, exc: ProblemError) -> JSONResponse:
        return problem_response(exc.code, exc.detail, exc.errors)

    @app.exception_handler(RequestValidationError)
    async def _validation(_: Request, exc: RequestValidationError) -> JSONResponse:
        return problem_response("VALIDATION_ERROR", "Request validation failed", validation_errors(exc))

    @app.exception_handler(StarletteHTTPException)
    async def _http(_: Request, exc: StarletteHTTPException) -> JSONResponse:
        if exc.status_code == 413:
            return problem_response("PAYLOAD_TOO_LARGE", "Payload too large")
        if exc.status_code == 400:
            return problem_response("VALIDATION_ERROR", "Request validation failed")
        # 404 and 405 (and anything else) look the same from outside.
        return problem_response("NOT_FOUND", "Resource not found")

    @app.exception_handler(Exception)
    async def _unexpected(_: Request, exc: Exception) -> JSONResponse:
        # Only the exception class is logged: its message could contain request data.
        log.error("unhandled_error", extra={"event": "unhandled_error", "errorType": type(exc).__name__})
        return problem_response("INTERNAL_ERROR", "Internal server error")
