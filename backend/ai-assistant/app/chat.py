"""POST /api/v1/assistant/chat (FR-AI-001, 006, 007, 008).

Body {"messages":[{"role":"user"|"assistant","content":string}]}: 1-10 messages,
each 1-500 characters and not blank, last one from the user, no unknown properties.
Response {"reply": string, "usedTools": [string]}, not streamed. Authorization is
optional and only ever forwarded to parcel-service by list_my_parcels.
"""

from __future__ import annotations

import asyncio
from typing import Annotated, Literal

from fastapi import APIRouter, Header, Request, Response
from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.config import MAX_MESSAGES
from app.errors import ASSISTANT_UNAVAILABLE_DETAIL, ProblemError
from app.llm.base import LlmUnavailable
from app.orchestrator import Orchestrator

MAX_CONTENT_CHARS = 500

router = APIRouter()


class ChatMessage(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    role: Literal["user", "assistant"]
    content: str = Field(min_length=1, max_length=MAX_CONTENT_CHARS)

    @field_validator("content")
    @classmethod
    def not_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("Content must not be blank")
        return value


class ChatRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    messages: list[ChatMessage] = Field(min_length=1, max_length=MAX_MESSAGES)

    @field_validator("messages")
    @classmethod
    def last_is_user(cls, messages: list[ChatMessage]) -> list[ChatMessage]:
        if messages and messages[-1].role != "user":
            raise ValueError("The last message must be from the user")
        return messages


class ChatResponse(BaseModel):
    reply: str
    usedTools: list[str]  # noqa: N815 - SRS field name


@router.post("/api/v1/assistant/chat", response_model=ChatResponse)
async def chat(body: ChatRequest, request: Request, response: Response,
               authorization: Annotated[str | None, Header()] = None) -> ChatResponse:
    orchestrator: Orchestrator = request.app.state.orchestrator
    budget = request.app.state.settings.request_budget_seconds
    try:
        # FR-AI-007: the whole chat (model calls and tools) must finish within 30 s.
        async with asyncio.timeout(budget):
            result = await orchestrator.chat([m.model_dump() for m in body.messages], authorization)
    except (LlmUnavailable, TimeoutError):
        # FR-AI-008: provider down, slow or misconfigured; no provider text in the response.
        raise ProblemError("ASSISTANT_UNAVAILABLE", ASSISTANT_UNAVAILABLE_DETAIL) from None
    response.headers["Cache-Control"] = "no-store"
    return ChatResponse(reply=result.reply, usedTools=result.used_tools)
