"""Pure ASGI middleware (no BaseHTTPMiddleware, so MCP responses are not buffered).

RequestContextMiddleware: accepts or generates X-Request-Id, returns it, and writes
one JSON access line per request (FR-AI-006: timing, route, status, request id, tool
names and tool status codes only).

BodyLimitMiddleware: FR-AI-007, bodies over 16 KB get 413 PAYLOAD_TOO_LARGE. The
gateway allows 1 MB, so the service enforces this itself, by Content-Length and by
counting the bytes actually received.
"""

from __future__ import annotations

import logging
import time
from collections import deque

from starlette.datastructures import Headers
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app import context
from app.errors import problem_response

log = logging.getLogger("swiftdrop.assistant.access")

MAX_BODY_BYTES = 16 * 1024
KNOWN_ROUTES = ("/api/v1/assistant/chat", "/mcp", "/health")


def _route(path: str) -> str:
    # Never log arbitrary paths: they are caller-controlled text.
    return path if path in KNOWN_ROUTES else "other"


class RequestContextMiddleware:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        request_id = context.resolve_request_id(Headers(scope=scope).get(context.REQUEST_ID_HEADER))
        ctx = context.start_request(request_id)
        started = time.perf_counter()
        status_holder = {"status": 500}

        async def send_with_id(message: Message) -> None:
            if message["type"] == "http.response.start":
                status_holder["status"] = message["status"]
                headers = [(k, v) for k, v in message.get("headers", []) if k.lower() != b"x-request-id"]
                headers.append((b"x-request-id", request_id.encode("latin-1")))
                message = {**message, "headers": headers}
            await send(message)

        try:
            await self.app(scope, receive, send_with_id)
        finally:
            log.info("request", extra={
                "event": "request",
                "requestId": request_id,
                "route": _route(scope.get("path", "")),
                "status": status_holder["status"],
                "durationMs": round((time.perf_counter() - started) * 1000, 1),
                "tools": list(ctx.tools),
            })


class BodyLimitMiddleware:
    def __init__(self, app: ASGIApp, max_bytes: int = MAX_BODY_BYTES) -> None:
        self.app = app
        self.max_bytes = max_bytes

    async def _reject(self, scope: Scope, receive: Receive, send: Send) -> None:
        await problem_response("PAYLOAD_TOO_LARGE", "Request body is larger than 16 KB")(scope, receive, send)

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or scope.get("method") in ("GET", "HEAD", "OPTIONS"):
            await self.app(scope, receive, send)
            return

        declared = Headers(scope=scope).get("content-length")
        if declared is not None:
            try:
                if int(declared) > self.max_bytes:
                    await self._reject(scope, receive, send)
                    return
            except ValueError:
                pass

        # Count what actually arrives (chunked bodies, a lying Content-Length).
        body = bytearray()
        trailing: Message | None = None
        while True:
            message = await receive()
            if message["type"] != "http.request":
                trailing = message
                break
            body.extend(message.get("body", b""))
            if len(body) > self.max_bytes:
                await self._reject(scope, receive, send)
                return
            if not message.get("more_body", False):
                break

        replay: deque[Message] = deque([{"type": "http.request", "body": bytes(body), "more_body": False}])
        if trailing is not None:
            replay.append(trailing)

        async def replay_receive() -> Message:
            if replay:
                return replay.popleft()
            return await receive()

        await self.app(scope, replay_receive, send)
