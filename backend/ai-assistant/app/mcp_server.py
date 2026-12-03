"""MCP server over Streamable HTTP at /mcp (FR-AI-009, AT-34).

- Same registry as the chat orchestrator: identical names, descriptions and schemas.
- Stateless, JSON responses (no SSE stream for the gateway to buffer).
- The optional `Authorization: Bearer` header is forwarded to list_my_parcels only
  (the registry strips it for every other tool).
- If an Origin header is present it must equal PUBLIC_BASE_URL, otherwise 403. The
  SDK's own Host/Origin (DNS-rebinding) check is turned off because it would refuse
  the container hostname and the gateway's forwarded Host; this Origin check replaces it.
- Mounted as a plain Route (not a Mount) so /mcp is served without a redirect to /mcp/.
"""

from __future__ import annotations

from contextlib import AbstractAsyncContextManager
from typing import Any

import mcp_types as types
from mcp.server import Server, ServerRequestContext
from mcp.server.streamable_http_manager import StreamableHTTPSessionManager
from mcp.server.transport_security import TransportSecuritySettings
from starlette.datastructures import Headers
from starlette.types import Receive, Scope, Send

from app.clients import ServiceClients
from app.config import Settings
from app.errors import problem_response
from app.middleware import MAX_BODY_BYTES
from app.tools.registry import ToolContext, ToolRegistry

INSTRUCTIONS = ("Read-only SwiftDrop tools: track a parcel, get a delivery quote in LKR, list the districts "
                "served and, with a customer bearer token, list the customer's recent parcels.")


def _authorization(ctx: ServerRequestContext[Any]) -> str | None:
    request = ctx.request
    headers = getattr(request, "headers", None)
    return headers.get("authorization") if headers is not None else None


class McpEndpoint:
    """ASGI app for /mcp: Origin check, then the SDK's stateless session manager."""

    def __init__(self, registry: ToolRegistry, clients: ServiceClients, settings: Settings) -> None:
        self.registry = registry
        self.clients = clients
        self.public_base_url = settings.public_base_url.rstrip("/")

        async def list_tools(_: ServerRequestContext[Any], __: types.PaginatedRequestParams | None) -> types.ListToolsResult:
            return types.ListToolsResult(tools=[
                types.Tool(name=tool.name, description=tool.description, input_schema=tool.input_schema)
                for tool in registry.tools
            ])

        async def call_tool(ctx: ServerRequestContext[Any], params: types.CallToolRequestParams) -> types.CallToolResult:
            tool_ctx = ToolContext(clients=clients, authorization=_authorization(ctx))
            result = await registry.run(params.name, params.arguments or {}, tool_ctx)
            return types.CallToolResult(content=[types.TextContent(type="text", text=result.text)],
                                        is_error=result.is_error)

        self.server: Server[Any] = Server("swiftdrop-assistant", version="1.0.0", instructions=INSTRUCTIONS,
                                          on_list_tools=list_tools, on_call_tool=call_tool)
        self.manager = StreamableHTTPSessionManager(
            app=self.server,
            stateless=True,
            json_response=True,
            security_settings=TransportSecuritySettings(enable_dns_rebinding_protection=False),
            max_request_body_size=MAX_BODY_BYTES,
        )

    def run(self) -> AbstractAsyncContextManager[None]:
        """Start the session manager; called once from the FastAPI lifespan."""
        return self.manager.run()

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        origin = Headers(scope=scope).get("origin")
        if origin is not None and origin.rstrip("/") != self.public_base_url:
            await problem_response("ACCESS_DENIED", "Origin not allowed")(scope, receive, send)
            return
        await self.manager.handle_request(scope, receive, send)
