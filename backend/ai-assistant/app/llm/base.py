"""LlmClient interface (SRS 11.1).

Messages, tool definitions and content blocks use the Anthropic Messages API shape
(text, tool_use, tool_result, thinking blocks as dicts). Both AnthropicLlmClient and
MockLlmClient speak it, so the orchestrator and its tests run the real tool-use
protocol whichever client is configured.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Any


class LlmUnavailable(Exception):
    """Provider unreachable, timed out, misconfigured or failing (FR-AI-008 -> 503)."""


@dataclass(frozen=True)
class LlmResponse:
    content: list[dict[str, Any]]
    stop_reason: str

    def tool_uses(self) -> list[dict[str, Any]]:
        return [block for block in self.content if block.get("type") == "tool_use"]

    def text(self) -> str:
        return "\n".join(block["text"] for block in self.content
                         if block.get("type") == "text" and block.get("text")).strip()


class LlmClient(ABC):
    @abstractmethod
    async def complete(self, *, system: str, messages: list[dict[str, Any]],
                       tools: list[dict[str, Any]]) -> LlmResponse:
        """One model turn. Raises LlmUnavailable for any provider problem."""

    async def aclose(self) -> None:  # noqa: B027 - optional hook
        return None
