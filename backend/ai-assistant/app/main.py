"""SwiftDrop AI Delivery Assistant (SRS section 11).

Run with: uvicorn app.main:create_app --factory --host 0.0.0.0 --port 8000
"""

from __future__ import annotations

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from starlette.routing import Route

from app.chat import router as chat_router
from app.clients import ServiceClients
from app.config import Settings, load_settings
from app.errors import install_exception_handlers
from app.llm.anthropic_client import AnthropicLlmClient
from app.llm.base import LlmClient
from app.llm.mock_client import MockLlmClient
from app.logging_setup import configure_logging
from app.mcp_server import McpEndpoint
from app.middleware import BodyLimitMiddleware, RequestContextMiddleware
from app.orchestrator import Orchestrator
from app.tools.registry import build_registry

log = logging.getLogger("swiftdrop.assistant")


def build_llm(settings: Settings) -> LlmClient:
    if settings.llm_provider == "anthropic":
        return AnthropicLlmClient(settings)
    return MockLlmClient()


def create_app(settings: Settings | None = None, *, llm: LlmClient | None = None) -> FastAPI:
    # FR-AI-011 / DEP-011: invalid configuration fails here, before the server starts.
    settings = settings or load_settings()
    configure_logging(settings.log_level)

    # One registry for chat and MCP (SRS 11.1).
    registry = build_registry()
    clients = ServiceClients(settings)
    llm = llm or build_llm(settings)
    orchestrator = Orchestrator(llm, registry, clients, settings)
    mcp = McpEndpoint(registry, clients, settings)

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        log.info("startup", extra={"event": "startup", "provider": settings.llm_provider,
                                   "providerConfigured": settings.provider_configured})
        try:
            # The MCP SDK's session manager must run for the app's lifetime (FR-AI-009).
            async with mcp.run():
                yield
        finally:
            await llm.aclose()
            await clients.aclose()

    app = FastAPI(title="SwiftDrop AI Assistant", docs_url=None, redoc_url=None, openapi_url=None,
                  redirect_slashes=False, lifespan=lifespan, telemetry={"logs": False})
    app.state.settings = settings
    app.state.registry = registry
    app.state.clients = clients
    app.state.orchestrator = orchestrator
    app.state.mcp = mcp
    install_exception_handlers(app)

    @app.get("/health")
    async def health() -> dict[str, object]:
        # FR-AI-011: provider status without the key; no upstream calls (DEP-005).
        return {"status": "UP", "provider": settings.llm_provider,
                "providerConfigured": settings.provider_configured}

    app.include_router(chat_router)
    # A Route, not a Mount: exactly /mcp, no redirect to /mcp/ (FR-AI-009).
    app.router.routes.append(Route("/mcp", endpoint=mcp))

    # Outermost first: request id wraps everything, including 413 answers.
    app.add_middleware(BodyLimitMiddleware)
    app.add_middleware(RequestContextMiddleware)
    return app
