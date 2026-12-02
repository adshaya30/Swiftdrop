"""SwiftDrop AI Delivery Assistant (SRS section 11).

Run with: uvicorn app.main:create_app --factory --host 0.0.0.0 --port 8000
"""

from __future__ import annotations

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.config import Settings, load_settings
from app.errors import install_exception_handlers
from app.logging_setup import configure_logging
from app.middleware import BodyLimitMiddleware, RequestContextMiddleware

log = logging.getLogger("swiftdrop.assistant")


def create_app(settings: Settings | None = None) -> FastAPI:
    # FR-AI-011 / DEP-011: invalid configuration fails here, before the server starts.
    settings = settings or load_settings()
    configure_logging(settings.log_level)

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        log.info("startup", extra={"event": "startup", "provider": settings.llm_provider,
                                   "providerConfigured": settings.provider_configured})
        yield

    app = FastAPI(title="SwiftDrop AI Assistant", docs_url=None, redoc_url=None, openapi_url=None,
                  lifespan=lifespan)
    app.state.settings = settings
    install_exception_handlers(app)

    @app.get("/health")
    async def health() -> dict[str, object]:
        # FR-AI-011: provider status without the key; no upstream calls (DEP-005).
        return {"status": "UP", "provider": settings.llm_provider,
                "providerConfigured": settings.provider_configured}

    # Outermost first: request id wraps everything, including 413 answers.
    app.add_middleware(BodyLimitMiddleware)
    app.add_middleware(RequestContextMiddleware)
    return app
