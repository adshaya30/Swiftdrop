"""AnthropicLlmClient: Claude Messages API with tool use (SRS 11.1, FR-AI-011).

- Model from LLM_MODEL (pinned claude-haiku-5-5), max_tokens = AI_MAX_OUTPUT_TOKENS (FR-AI-007).
- The model thinks adaptively by default and thinking counts toward max_tokens, so
  effort is set to "low" to keep short answers inside the 600-token budget.
- Thinking blocks are returned with the other blocks and sent back unchanged in the
  tool loop, as the API requires.
- Every SDK error (connection, timeout, auth, rate limit, 5xx, bad request) becomes
  LlmUnavailable -> 503 ASSISTANT_UNAVAILABLE (FR-AI-008); no provider text leaves.
"""

from __future__ import annotations

import logging
from typing import Any

import anthropic

from app.config import Settings
from app.llm.base import LlmClient, LlmResponse, LlmUnavailable

log = logging.getLogger("swiftdrop.assistant.llm")

# Per HTTP attempt; the orchestrator's 30 s budget bounds the whole chat (FR-AI-007).
REQUEST_TIMEOUT_SECONDS = 20.0
CONNECT_TIMEOUT_SECONDS = 5.0
MAX_RETRIES = 1
EFFORT = "low"


def _to_param(block: Any) -> dict[str, Any]:
    """Response block -> request block, keeping only the fields the API accepts back."""
    kind = getattr(block, "type", None)
    if kind == "text":
        return {"type": "text", "text": block.text}
    if kind == "tool_use":
        return {"type": "tool_use", "id": block.id, "name": block.name, "input": block.input}
    if kind == "thinking":
        return {"type": "thinking", "thinking": block.thinking, "signature": block.signature}
    if kind == "redacted_thinking":
        return {"type": "redacted_thinking", "data": block.data}
    return block.model_dump(mode="json", exclude_none=True)


class AnthropicLlmClient(LlmClient):
    def __init__(self, settings: Settings, http_client: Any = None) -> None:
        self._settings = settings
        self._client: anthropic.AsyncAnthropic | None = None
        if settings.anthropic_api_key:
            self._client = anthropic.AsyncAnthropic(
                api_key=settings.anthropic_api_key,
                timeout=anthropic.Timeout(REQUEST_TIMEOUT_SECONDS, connect=CONNECT_TIMEOUT_SECONDS),
                max_retries=MAX_RETRIES,
                http_client=http_client,
            )

    async def complete(self, *, system: str, messages: list[dict[str, Any]],
                       tools: list[dict[str, Any]]) -> LlmResponse:
        if self._client is None:
            # FR-AI-011: provider anthropic without a key -> chat answers 503.
            raise LlmUnavailable("provider not configured")
        try:
            response = await self._client.messages.create(
                model=self._settings.llm_model,
                max_tokens=self._settings.max_output_tokens,
                system=system,
                messages=messages,  # type: ignore[arg-type]
                tools=tools,  # type: ignore[arg-type]
                output_config={"effort": EFFORT},
            )
        except anthropic.AnthropicError as exc:
            log.warning("llm_unavailable", extra={"event": "llm_unavailable", "errorType": type(exc).__name__})
            raise LlmUnavailable(type(exc).__name__) from None
        return LlmResponse(content=[_to_param(block) for block in response.content],
                           stop_reason=response.stop_reason or "end_turn")

    async def aclose(self) -> None:
        if self._client is not None:
            await self._client.close()
