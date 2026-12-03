"""Phase E: MCP Streamable HTTP endpoint at /mcp (FR-AI-009, AT-34).

The client is the official `mcp.Client` speaking Streamable HTTP to the real FastAPI
app through an in-process ASGI transport; only the SwiftDrop services are mocked.
"""

from __future__ import annotations

import json
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import httpx2
import pytest
import respx
from fastapi import FastAPI
from fastapi.testclient import TestClient
from mcp import Client
from mcp.client.streamable_http import streamable_http_client

from app.main import create_app
from app.tools.registry import build_registry
from tests.conftest import PARCEL, PUBLIC, TRACKING, make_settings
from tests.fixtures import TRACKING_NUMBER, TRACKING_VIEW, parcels_page

TRACK_URL = f"{TRACKING}/api/v1/public/tracking/{TRACKING_NUMBER}"
INITIALIZE = {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {
    "protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "test", "version": "1"}}}
MCP_HEADERS = {"Accept": "application/json, text/event-stream", "Content-Type": "application/json"}


@asynccontextmanager
async def mcp_client(app: FastAPI, mode: str = "legacy", headers: dict[str, str] | None = None) -> AsyncIterator[Client]:
    async with app.router.lifespan_context(app):
        http = httpx2.AsyncClient(transport=httpx2.ASGITransport(app=app), base_url="http://ai-assistant:8000",
                                  headers=headers or {})
        async with http:
            transport = streamable_http_client("http://ai-assistant:8000/mcp", http_client=http)
            async with Client(transport, mode=mode) as client:
                yield client


@pytest.mark.req("AT-34")
@pytest.mark.parametrize("mode", ["legacy", "auto"])
@respx.mock
async def test_mcp_client_initializes_lists_four_tools_and_tracks(mode: str) -> None:
    respx.get(TRACK_URL).respond(200, json=TRACKING_VIEW)
    app = create_app(make_settings())
    async with mcp_client(app, mode=mode) as client:
        listed = await client.list_tools()
        result = await client.call_tool("track_parcel", {"trackingNumber": TRACKING_NUMBER})

    expected = build_registry().definitions()
    assert [t.name for t in listed.tools] == ["track_parcel", "get_delivery_quote", "list_service_districts",
                                             "list_my_parcels"]
    for tool, definition in zip(listed.tools, expected, strict=True):
        assert tool.description == definition["description"]
        assert tool.input_schema == definition["input_schema"]
    assert result.is_error is False
    data = json.loads(result.content[0].text)
    assert data["trackingNumber"] == TRACKING_NUMBER and data["statusLabel"] == "In transit"


@pytest.mark.req("FR-AI-009")
@respx.mock
async def test_mcp_tool_errors_are_is_error_results() -> None:
    respx.get(TRACK_URL).respond(404, json={"code": "NOT_FOUND"})
    async with mcp_client(create_app(make_settings())) as client:
        missing = await client.call_tool("track_parcel", {"trackingNumber": TRACKING_NUMBER})
        login = await client.call_tool("list_my_parcels", {})
    assert missing.is_error is True and "No parcel found" in missing.content[0].text
    assert login.is_error is True and login.content[0].text == "This needs a customer login"


@pytest.mark.req("FR-AI-009")
@respx.mock
async def test_mcp_bearer_token_is_forwarded_only_to_list_my_parcels() -> None:
    parcels = respx.get(url__startswith=f"{PARCEL}/api/v1/customer/parcels").respond(200, json=parcels_page())
    track = respx.get(TRACK_URL).respond(200, json=TRACKING_VIEW)
    token = "Bearer customer.jwt.token"
    async with mcp_client(create_app(make_settings()), headers={"Authorization": token}) as client:
        mine = await client.call_tool("list_my_parcels", {"limit": 2})
        await client.call_tool("track_parcel", {"trackingNumber": TRACKING_NUMBER})
    assert mine.is_error is False
    assert parcels.calls.last.request.headers["Authorization"] == token
    assert "Authorization" not in track.calls.last.request.headers
    assert "Nimal" not in mine.content[0].text  # same PII whitelist as chat


@pytest.mark.req("FR-AI-009")
def test_registry_objects_are_shared_by_chat_and_mcp() -> None:
    app = create_app(make_settings())
    assert app.state.mcp.registry is app.state.orchestrator.registry is app.state.registry
    assert app.state.mcp.clients is app.state.orchestrator.clients


@pytest.mark.req("FR-AI-009")
def test_mcp_path_is_exact_without_redirect() -> None:
    with TestClient(create_app(make_settings()), follow_redirects=False) as c:
        ok = c.post("/mcp", json=INITIALIZE, headers=MCP_HEADERS)
        slash = c.post("/mcp/", json=INITIALIZE, headers=MCP_HEADERS)
    assert ok.status_code == 200
    assert ok.json()["result"]["serverInfo"]["name"] == "swiftdrop-assistant"
    assert slash.status_code == 404  # no 307 redirect


@pytest.mark.req("FR-AI-009")
@pytest.mark.parametrize("origin,status", [
    (None, 200), (PUBLIC, 200), (PUBLIC + "/", 200),
    ("http://evil.example", 403), ("http://localhost:6274", 403), ("null", 403),
])
def test_mcp_origin_must_equal_public_base_url(origin: str | None, status: int) -> None:
    headers = dict(MCP_HEADERS)
    if origin is not None:
        headers["Origin"] = origin
    with TestClient(create_app(make_settings())) as c:
        response = c.post("/mcp", json=INITIALIZE, headers=headers)
    assert response.status_code == status
    if status == 403:
        assert response.json()["code"] == "ACCESS_DENIED"


@pytest.mark.req("FR-AI-009")
def test_mcp_accepts_the_container_and_gateway_host_headers() -> None:
    with TestClient(create_app(make_settings())) as c:
        for host in ("ai-assistant:8000", "localhost:8080", "swiftdrop.example.com"):
            assert c.post("/mcp", json=INITIALIZE, headers={**MCP_HEADERS, "Host": host}).status_code == 200


@pytest.mark.req("FR-AI-007")
def test_mcp_body_over_16kb_is_413() -> None:
    with TestClient(create_app(make_settings())) as c:
        response = c.post("/mcp", content=b"{" + b" " * (17 * 1024) + b"}", headers=MCP_HEADERS)
    assert response.status_code == 413 and response.json()["code"] == "PAYLOAD_TOO_LARGE"
