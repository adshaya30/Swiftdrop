"""Per-request context: request id (X-Request-Id) and the tool log entries.

FR-AI-006: the request log line carries only timing, route, status, request id,
tool names and tool status codes, so tool handlers record into this context
instead of logging payloads themselves.
"""

from __future__ import annotations

import re
import uuid
from contextvars import ContextVar
from dataclasses import dataclass, field

REQUEST_ID_HEADER = "X-Request-Id"
# Same accepted shape as the gateway (api-gateway GatewayConfiguration).
_REQUEST_ID_PATTERN = re.compile(r"[A-Za-z0-9._-]{1,128}")


@dataclass
class RequestLogContext:
    request_id: str
    tools: list[dict[str, object]] = field(default_factory=list)

    def record_tool(self, name: str, status: int | str) -> None:
        self.tools.append({"name": name, "status": status})


_current: ContextVar[RequestLogContext | None] = ContextVar("swiftdrop_request", default=None)


def resolve_request_id(incoming: str | None) -> str:
    """Accept a well-formed incoming id, otherwise generate one (SRS 7.2)."""
    if incoming and _REQUEST_ID_PATTERN.fullmatch(incoming):
        return incoming
    return str(uuid.uuid4())


def start_request(request_id: str) -> RequestLogContext:
    ctx = RequestLogContext(request_id=request_id)
    _current.set(ctx)
    return ctx


def current() -> RequestLogContext | None:
    return _current.get()


def current_request_id() -> str | None:
    ctx = _current.get()
    return ctx.request_id if ctx else None
