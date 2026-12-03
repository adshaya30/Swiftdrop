"""Chat orchestrator: the tool-use loop (FR-AI-002).

Call the LLM with the tool definitions, run the tools it asks for, send the results
back as tool_result blocks (tool_use_id, is_error), and repeat until it gives a final
answer. At most AI_MAX_TOOL_ITERATIONS model calls are made; if the last one still
asks for tools, the reply is the polite "I could not complete that."

usedTools lists each tool name once, in the order the tools were first used.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from app.clients import ServiceClients
from app.config import Settings
from app.llm.base import LlmClient
from app.prompts import SYSTEM_PROMPT, wrap_tool_result
from app.tools.registry import ToolContext, ToolRegistry

COULD_NOT_COMPLETE = "I could not complete that. Please try again, or ask in a different way."
REFUSAL_REPLY = ("Sorry, I can't help with that. I can help with tracking parcels, delivery prices, "
                 "the areas SwiftDrop serves and how to use SwiftDrop.")


@dataclass(frozen=True)
class ChatResult:
    reply: str
    used_tools: list[str]


def prepare_messages(messages: list[dict[str, str]], history_limit: int) -> list[dict[str, Any]]:
    """Keep the last AI_HISTORY_LIMIT messages, start with a user turn, merge same-role neighbours."""
    recent = messages[-history_limit:]
    while recent and recent[0]["role"] != "user":
        recent = recent[1:]
    merged: list[dict[str, Any]] = []
    for message in recent:
        if merged and merged[-1]["role"] == message["role"]:
            merged[-1]["content"] += "\n\n" + message["content"]
        else:
            merged.append({"role": message["role"], "content": message["content"]})
    return merged


class Orchestrator:
    def __init__(self, llm: LlmClient, registry: ToolRegistry, clients: ServiceClients, settings: Settings) -> None:
        self.llm = llm
        self.registry = registry
        self.clients = clients
        self.settings = settings

    async def chat(self, messages: list[dict[str, str]], authorization: str | None = None) -> ChatResult:
        conversation = prepare_messages(messages, self.settings.history_limit)
        tools = self.registry.definitions()
        used: list[str] = []
        # The Authorization header lives only here and in ToolContext; never in a prompt.
        tool_ctx = ToolContext(clients=self.clients, authorization=authorization)

        for iteration in range(1, self.settings.max_tool_iterations + 1):
            response = await self.llm.complete(system=SYSTEM_PROMPT, messages=conversation, tools=tools)
            tool_uses = response.tool_uses()
            if response.stop_reason == "refusal":
                return ChatResult(REFUSAL_REPLY, used)
            if response.stop_reason != "tool_use" or not tool_uses:
                return ChatResult(response.text() or COULD_NOT_COMPLETE, used)
            if iteration == self.settings.max_tool_iterations:
                break  # the model would never see these results

            conversation.append({"role": "assistant", "content": response.content})
            results = []
            for call in tool_uses:
                name = str(call.get("name"))
                result = await self.registry.run(name, call.get("input"), tool_ctx)
                if name not in used:
                    used.append(name)
                results.append({
                    "type": "tool_result",
                    "tool_use_id": call["id"],
                    "content": wrap_tool_result(name, result.text),
                    "is_error": result.is_error,
                })
            # All results of one turn go back in a single user message.
            conversation.append({"role": "user", "content": results})

        return ChatResult(COULD_NOT_COMPLETE, used)
