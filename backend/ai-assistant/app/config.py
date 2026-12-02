"""Service configuration from environment variables (SRS 9.2, FR-AI-011).

Invalid values fail fast at startup (DEP-011). A missing ANTHROPIC_API_KEY is not
an error: the service starts, /health reports the provider as unconfigured and chat
answers 503 ASSISTANT_UNAVAILABLE (FR-AI-008, FR-AI-011).
"""

from __future__ import annotations

import os
from collections.abc import Mapping
from dataclasses import dataclass, field

VALID_PROVIDERS = ("anthropic", "mock")
VALID_LOG_LEVELS = ("DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL")

# FR-AI-011: pinned model; changing it needs a change request (SRS 1.1).
DEFAULT_MODEL = "claude-haiku-5-5"

# FR-AI-001: the request may carry at most 10 messages.
MAX_MESSAGES = 10


class ConfigError(ValueError):
    """Raised when an environment variable has an invalid value."""


@dataclass(frozen=True)
class Settings:
    llm_provider: str = "mock"
    llm_model: str = DEFAULT_MODEL
    # repr=False keeps the key out of logs and tracebacks.
    anthropic_api_key: str = field(default="", repr=False)
    tracking_service_url: str = "http://tracking-service:8085"
    pricing_service_url: str = "http://pricing-service:8083"
    parcel_service_url: str = "http://parcel-service:8082"
    public_base_url: str = "http://localhost:8080"
    max_tool_iterations: int = 5
    max_output_tokens: int = 600
    history_limit: int = MAX_MESSAGES
    log_level: str = "INFO"
    # FR-AI-007: whole chat request budget; NFR-REL-006 outbound timeouts.
    request_budget_seconds: float = 30.0
    connect_timeout_seconds: float = 5.0
    read_timeout_seconds: float = 10.0

    @property
    def provider_configured(self) -> bool:
        """FR-AI-011: mock needs nothing; anthropic needs a key."""
        return self.llm_provider == "mock" or bool(self.anthropic_api_key)


def _int(env: Mapping[str, str], name: str, default: int, low: int, high: int) -> int:
    raw = env.get(name, "").strip()
    if not raw:
        return default
    try:
        value = int(raw)
    except ValueError:
        raise ConfigError(f"{name} must be an integer between {low} and {high}") from None
    if not low <= value <= high:
        raise ConfigError(f"{name} must be an integer between {low} and {high}")
    return value


def _url(env: Mapping[str, str], name: str, default: str) -> str:
    value = env.get(name, "").strip() or default
    if not value.startswith(("http://", "https://")):
        raise ConfigError(f"{name} must be an http(s) URL")
    return value.rstrip("/")


def load_settings(env: Mapping[str, str] | None = None) -> Settings:
    env = os.environ if env is None else env

    provider = (env.get("LLM_PROVIDER", "").strip() or "mock").lower()
    if provider not in VALID_PROVIDERS:
        # FR-AI-011: invalid provider fails fast at startup.
        raise ConfigError("LLM_PROVIDER must be 'anthropic' or 'mock'")

    log_level = (env.get("LOG_LEVEL", "").strip() or "INFO").upper()
    if log_level not in VALID_LOG_LEVELS:
        raise ConfigError(f"LOG_LEVEL must be one of {', '.join(VALID_LOG_LEVELS)}")

    return Settings(
        llm_provider=provider,
        llm_model=env.get("LLM_MODEL", "").strip() or DEFAULT_MODEL,
        anthropic_api_key=env.get("ANTHROPIC_API_KEY", "").strip(),
        tracking_service_url=_url(env, "TRACKING_SERVICE_URL", Settings.tracking_service_url),
        pricing_service_url=_url(env, "PRICING_SERVICE_URL", Settings.pricing_service_url),
        parcel_service_url=_url(env, "PARCEL_SERVICE_URL", Settings.parcel_service_url),
        public_base_url=_url(env, "PUBLIC_BASE_URL", Settings.public_base_url),
        max_tool_iterations=_int(env, "AI_MAX_TOOL_ITERATIONS", 5, 1, 10),
        max_output_tokens=_int(env, "AI_MAX_OUTPUT_TOKENS", 600, 64, 4096),
        history_limit=_int(env, "AI_HISTORY_LIMIT", MAX_MESSAGES, 1, MAX_MESSAGES),
        log_level=log_level,
    )
