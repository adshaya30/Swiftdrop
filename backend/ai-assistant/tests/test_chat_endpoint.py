"""Phase D: POST /api/v1/assistant/chat (FR-AI-001, 006, 007, 008, 011)."""

from __future__ import annotations

import asyncio
import json
import logging
from typing import Any

import pytest
import respx
from fastapi.testclient import TestClient

from app.llm.base import LlmClient, LlmResponse, LlmUnavailable
from app.main import create_app
from tests.conftest import PARCEL, TRACKING, make_settings
from tests.fixtures import TRACKING_NUMBER, TRACKING_VIEW, parcels_page

CHAT = "/api/v1/assistant/chat"
TRACK_URL = f"{TRACKING}/api/v1/public/tracking/{TRACKING_NUMBER}"


def body(*messages: tuple[str, str]) -> dict[str, Any]:
    return {"messages": [{"role": role, "content": content} for role, content in messages]}


@pytest.fixture
def client() -> TestClient:
    with TestClient(create_app(make_settings())) as c:
        yield c


def assert_problem(response, status: int, code: str) -> dict[str, Any]:
    assert response.status_code == status
    assert response.headers["content-type"].startswith("application/problem+json")
    data = response.json()
    assert data["code"] == code and data["status"] == status
    assert data["type"] == "https://swiftdrop.example/errors/" + code.lower().replace("_", "-")
    assert data["traceId"] == response.headers["X-Request-Id"]
    assert set(data) == {"type", "title", "status", "detail", "code", "traceId", "timestamp", "errors"}
    return data


@pytest.mark.req("FR-AI-001")
@respx.mock
def test_chat_returns_reply_and_used_tools(client: TestClient) -> None:
    respx.get(TRACK_URL).respond(200, json=TRACKING_VIEW)
    response = client.post(CHAT, json=body(("user", f"Where is my parcel? {TRACKING_NUMBER}")),
                           headers={"X-Request-Id": "chat-1"})
    assert response.status_code == 200
    assert response.headers["X-Request-Id"] == "chat-1"
    assert response.headers["Cache-Control"] == "no-store"
    data = response.json()
    assert set(data) == {"reply", "usedTools"}
    assert data["usedTools"] == ["track_parcel"] and "In transit" in data["reply"]


@pytest.mark.req("FR-AI-001")
def test_ten_messages_of_500_chars_are_accepted(client: TestClient) -> None:
    messages = [("user" if i % 2 == 0 else "assistant", "a" * 500) for i in range(9)] + [("user", "hello")]
    assert client.post(CHAT, json=body(*messages)).status_code == 200


@pytest.mark.req("FR-AI-001")
@pytest.mark.parametrize("payload,field", [
    ({"messages": []}, "messages"),
    (body(*[("user", "hi")] * 11), "messages"),
    (body(("user", "x" * 501)), "messages[0].content"),
    (body(("user", "")), "messages[0].content"),
    (body(("user", "   \n ")), "messages[0].content"),
    (body(("system", "hi")), "messages[0].role"),
    (body(("user", "hi"), ("assistant", "hello")), "messages"),
    ({"messages": [{"role": "user", "content": "hi", "name": "x"}]}, "messages[0].name"),
    ({"messages": [{"role": "user", "content": "hi"}], "stream": True}, "stream"),
    ({"messages": [{"role": "user", "content": 42}]}, "messages[0].content"),
    ({}, "messages"),
])
def test_invalid_bodies_are_400_validation_error(client: TestClient, payload: dict, field: str) -> None:
    data = assert_problem(client.post(CHAT, json=payload), 400, "VALIDATION_ERROR")
    assert field in [e["field"] for e in data["errors"]]
    for error in data["errors"]:
        assert set(error) == {"field", "message"}


def test_last_message_rule_has_a_readable_message(client: TestClient) -> None:
    data = assert_problem(client.post(CHAT, json=body(("user", "hi"), ("assistant", "yo"))), 400, "VALIDATION_ERROR")
    assert {"field": "messages", "message": "The last message must be from the user"} in data["errors"]


@pytest.mark.req("FR-AI-001")
def test_invalid_json_is_400(client: TestClient) -> None:
    response = client.post(CHAT, content=b'{"messages": [', headers={"Content-Type": "application/json"})
    data = assert_problem(response, 400, "VALIDATION_ERROR")
    assert data["errors"][0]["message"] == "Malformed JSON"


def test_fastapi_default_422_never_leaks(client: TestClient) -> None:
    response = client.post(CHAT, json={"messages": "nope"})
    assert response.status_code == 400 and "detail" in response.json()
    assert not isinstance(response.json()["detail"], list)


@pytest.mark.req("FR-AI-007")
def test_body_over_16kb_by_content_length_is_413(client: TestClient) -> None:
    payload = json.dumps(body(("user", "hi"))).encode() + b" " * (16 * 1024)
    assert_problem(client.post(CHAT, content=payload, headers={"Content-Type": "application/json"}),
                   413, "PAYLOAD_TOO_LARGE")


@pytest.mark.req("FR-AI-007")
def test_body_over_16kb_without_content_length_is_413(client: TestClient) -> None:
    def chunks():
        yield b'{"messages": [{"role": "user", "content": "hi"}]'
        for _ in range(20):
            yield b" " * 1024
        yield b"}"

    response = client.post(CHAT, content=chunks(), headers={"Content-Type": "application/json"})
    assert "content-length" not in {k.lower() for k in response.request.headers}
    assert_problem(response, 413, "PAYLOAD_TOO_LARGE")


def test_body_just_under_16kb_is_accepted(client: TestClient) -> None:
    payload = json.dumps(body(("user", "hi"))).encode()
    payload = payload[:-1] + b" " * (16 * 1024 - len(payload)) + b"}"
    assert len(payload) == 16 * 1024
    assert client.post(CHAT, content=payload, headers={"Content-Type": "application/json"}).status_code == 200


def test_get_on_chat_is_not_found_problem(client: TestClient) -> None:
    assert_problem(client.get(CHAT), 404, "NOT_FOUND")


# --- provider failures (FR-AI-008, FR-AI-011) ------------------------------------------------

@pytest.mark.req("FR-AI-011")
def test_anthropic_without_key_starts_and_chat_is_503() -> None:
    with TestClient(create_app(make_settings(llm_provider="anthropic", anthropic_api_key=""))) as c:
        assert c.get("/health").json()["providerConfigured"] is False
        data = assert_problem(c.post(CHAT, json=body(("user", "hi"))), 503, "ASSISTANT_UNAVAILABLE")
    assert data["detail"] == "The assistant is unavailable right now"


class FailingLlm(LlmClient):
    async def complete(self, **_: Any) -> LlmResponse:
        raise LlmUnavailable("RateLimitError: provider said something secret")


class HangingLlm(LlmClient):
    async def complete(self, **_: Any) -> LlmResponse:
        await asyncio.sleep(5)
        raise AssertionError("budget not enforced")  # pragma: no cover


@pytest.mark.req("FR-AI-008")
def test_provider_error_is_503_without_provider_text() -> None:
    with TestClient(create_app(make_settings(), llm=FailingLlm())) as c:
        response = c.post(CHAT, json=body(("user", "hi")))
    assert_problem(response, 503, "ASSISTANT_UNAVAILABLE")
    assert "secret" not in response.text and "RateLimit" not in response.text


@pytest.mark.req("FR-AI-007")
def test_request_budget_exceeded_is_503() -> None:
    settings = make_settings(request_budget_seconds=0.2)
    with TestClient(create_app(settings, llm=HangingLlm())) as c:
        assert_problem(c.post(CHAT, json=body(("user", "hi"))), 503, "ASSISTANT_UNAVAILABLE")


def test_unexpected_orchestrator_error_is_500_without_internals() -> None:
    class BrokenLlm(LlmClient):
        async def complete(self, **_: Any) -> LlmResponse:
            raise ZeroDivisionError("/srv/app/orchestrator.py line 12")

    with TestClient(create_app(make_settings(), llm=BrokenLlm()), raise_server_exceptions=False) as c:
        response = c.post(CHAT, json=body(("user", "hi")))
    assert_problem(response, 500, "INTERNAL_ERROR")
    assert "orchestrator" not in response.text and "ZeroDivision" not in response.text


# --- logging and privacy (FR-AI-006) ---------------------------------------------------------

@pytest.mark.req("FR-AI-006")
@respx.mock
def test_message_content_reply_and_token_are_never_logged(caplog: pytest.LogCaptureFixture,
                                                          capsys: pytest.CaptureFixture[str]) -> None:
    secret_text = "zebra-quokka-7731"
    token = "Bearer eyJhbGciOiJSUzI1NiJ9.sensitive-payload.sig"
    respx.get(TRACK_URL).respond(200, json=TRACKING_VIEW)
    respx.get(url__startswith=f"{PARCEL}/api/v1/customer/parcels").respond(200, json=parcels_page())
    app = create_app(make_settings(log_level="DEBUG"))
    logging.getLogger().addHandler(caplog.handler)  # create_app installs its own handler
    caplog.set_level(logging.DEBUG)
    with TestClient(app) as c:
        r1 = c.post(CHAT, json=body(("user", f"{secret_text} where is {TRACKING_NUMBER}?")),
                    headers={"Authorization": token, "X-Request-Id": "log-test"})
        r2 = c.post(CHAT, json=body(("user", f"{secret_text} show my parcels")), headers={"Authorization": token})
    assert r1.status_code == r2.status_code == 200

    captured = capsys.readouterr().out
    everything = captured + "\n".join(str(record.__dict__) for record in caplog.records)
    for forbidden in (secret_text, "sensitive-payload", "In transit", "Nimal", "+94771234567", "Colombo"):
        assert forbidden not in everything, f"{forbidden!r} was logged"

    lines = [json.loads(line) for line in captured.splitlines() if line.startswith("{")]
    access = [line for line in lines if line.get("event") == "request" and line.get("requestId") == "log-test"]
    assert access == [{
        "timestamp": access[0]["timestamp"], "level": "INFO", "logger": "swiftdrop.assistant.access",
        "message": "request", "event": "request", "requestId": "log-test", "route": CHAT, "status": 200,
        "durationMs": access[0]["durationMs"], "tools": [{"name": "track_parcel", "status": 200}]}]


@pytest.mark.req("FR-AI-006")
def test_unknown_paths_are_not_logged_verbatim(capsys: pytest.CaptureFixture[str]) -> None:
    with TestClient(create_app(make_settings())) as c:
        c.get("/my-secret-path-123")
    assert "my-secret-path-123" not in capsys.readouterr().out


def test_library_log_messages_are_dropped(capsys: pytest.CaptureFixture[str]) -> None:
    create_app(make_settings())
    logging.getLogger("mcp.server").warning("Invalid Origin header: http://evil.example with token abc")
    out = capsys.readouterr().out
    assert "evil.example" not in out and '"event": "library_log"' in out
