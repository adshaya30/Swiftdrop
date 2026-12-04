"""Phase A: configuration, /health, Problem Details, request id, body limit."""

from __future__ import annotations

import pytest
from opentelemetry import _logs
from fastapi.testclient import TestClient

from app.config import ConfigError, Settings, load_settings
from app.main import create_app
from tests.conftest import make_settings


@pytest.mark.req("FR-AI-011")
def test_defaults_match_srs_9_2() -> None:
    s = load_settings({})
    assert s.llm_provider == "mock"
    assert s.llm_model == "claude-haiku-5-5"
    assert (s.max_tool_iterations, s.max_output_tokens, s.history_limit) == (5, 600, 10)
    assert s.tracking_service_url == "http://tracking-service:8085"
    assert s.pricing_service_url == "http://pricing-service:8083"
    assert s.parcel_service_url == "http://parcel-service:8082"


@pytest.mark.req("FR-AI-011")
@pytest.mark.parametrize("env", [
    {"LLM_PROVIDER": "openai"},
    {"AI_MAX_TOOL_ITERATIONS": "zero"},
    {"AI_HISTORY_LIMIT": "11"},
    {"LOG_LEVEL": "LOUD"},
    {"PRICING_SERVICE_URL": "pricing:8083"},
])
def test_invalid_configuration_fails_fast(env: dict[str, str]) -> None:
    with pytest.raises(ConfigError):
        load_settings(env)


@pytest.mark.req("FR-AI-011")
def test_invalid_provider_fails_app_startup(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LLM_PROVIDER", "bogus")
    with pytest.raises(ConfigError):
        create_app()


@pytest.mark.req("FR-AI-011")
def test_key_is_not_in_settings_repr() -> None:
    s = load_settings({"LLM_PROVIDER": "anthropic", "ANTHROPIC_API_KEY": "sk-test-secret-value"})
    assert "sk-test-secret-value" not in repr(s)
    assert s.provider_configured


@pytest.mark.req("FR-AI-011")
def test_health_reports_unconfigured_anthropic_without_key() -> None:
    with TestClient(create_app(make_settings(llm_provider="anthropic", anthropic_api_key=""))) as client:
        response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "UP", "provider": "anthropic", "providerConfigured": False}


@pytest.mark.req("FR-AI-011")
def test_health_never_exposes_the_key() -> None:
    settings = make_settings(llm_provider="anthropic", anthropic_api_key="sk-test-do-not-leak")
    with TestClient(create_app(settings)) as client:
        response = client.get("/health")
    assert response.json()["providerConfigured"] is True
    assert "sk-test-do-not-leak" not in response.text


def test_health_mock_provider(settings: Settings) -> None:
    with TestClient(create_app(settings)) as client:
        assert client.get("/health").json() == {"status": "UP", "provider": "mock", "providerConfigured": True}


def test_health_with_configured_otel_logger_provider(settings: Settings, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(_logs, "get_logger_provider", lambda: object())
    with TestClient(create_app(settings)) as client:
        assert client.get("/health").status_code == 200


def test_request_id_is_echoed_and_generated(settings: Settings) -> None:
    with TestClient(create_app(settings)) as client:
        echoed = client.get("/health", headers={"X-Request-Id": "abc-123"})
        generated = client.get("/health")
        invalid = client.get("/health", headers={"X-Request-Id": "bad id with spaces"})
    assert echoed.headers["X-Request-Id"] == "abc-123"
    assert len(generated.headers["X-Request-Id"]) == 36
    assert invalid.headers["X-Request-Id"] != "bad id with spaces"


def test_unknown_route_is_problem_details(settings: Settings) -> None:
    with TestClient(create_app(settings)) as client:
        response = client.get("/nope", headers={"X-Request-Id": "trace-1"})
    assert response.status_code == 404
    assert response.headers["content-type"].startswith("application/problem+json")
    body = response.json()
    assert body["code"] == "NOT_FOUND"
    assert body["type"] == "https://swiftdrop.example/errors/not-found"
    assert body["traceId"] == "trace-1"
    assert set(body) == {"type", "title", "status", "detail", "code", "traceId", "timestamp", "errors"}


def test_unexpected_exception_is_500_with_trace_id_only(settings: Settings) -> None:
    app = create_app(settings)

    @app.get("/boom")
    async def boom() -> None:
        raise RuntimeError("secret internal detail at /srv/app.py")

    with TestClient(app, raise_server_exceptions=False) as client:
        response = client.get("/boom", headers={"X-Request-Id": "trace-500"})
    assert response.status_code == 500
    body = response.json()
    assert body["code"] == "INTERNAL_ERROR"
    assert body["traceId"] == "trace-500"
    assert "secret" not in response.text and "RuntimeError" not in response.text


@pytest.mark.req("FR-AI-007")
def test_body_over_16kb_is_rejected_by_content_length(settings: Settings) -> None:
    with TestClient(create_app(settings)) as client:
        response = client.post("/anything", content=b"x" * (16 * 1024 + 1),
                               headers={"Content-Type": "application/json"})
    assert response.status_code == 413
    assert response.json()["code"] == "PAYLOAD_TOO_LARGE"
    assert "X-Request-Id" in response.headers
