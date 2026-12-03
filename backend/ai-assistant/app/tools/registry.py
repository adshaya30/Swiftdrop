"""The single tool registry (SRS 11.1, 11.3).

The chat orchestrator and the MCP server both read this registry, so they expose
the same names, descriptions and JSON input schemas (FR-AI-009). `run` is the only
way a tool is executed: it validates the arguments against the schema, turns every
failure into a plain tool error text (never a stack trace, URL or class name),
truncates results to 4,000 characters (FR-AI-007) and records the tool name and
status for the request log (FR-AI-006).
"""

from __future__ import annotations

import logging
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass
from typing import Any

from app import context
from app.clients import ServiceClients

log = logging.getLogger("swiftdrop.assistant.tools")

TOOL_RESULT_LIMIT = 4000
TRUNCATION_MARKER = "\n[truncated: result shortened to 4000 characters]"
INVALID_INPUT = "The tool input was not valid: {reason}"
TOOL_FAILED = "The tool failed. The information could not be retrieved."


@dataclass(frozen=True)
class ToolContext:
    clients: ServiceClients
    # Only list_my_parcels ever receives the caller's Authorization header.
    authorization: str | None = None


@dataclass(frozen=True)
class ToolResult:
    text: str
    is_error: bool = False
    upstream_status: int | None = None


Handler = Callable[[dict[str, Any], ToolContext], Awaitable[ToolResult]]


@dataclass(frozen=True)
class Tool:
    name: str
    description: str
    input_schema: dict[str, Any]
    handler: Handler
    needs_authorization: bool = False

    def definition(self) -> dict[str, Any]:
        """The shape the Anthropic Messages API expects (name, description, input_schema)."""
        return {"name": self.name, "description": self.description, "input_schema": self.input_schema}


def truncate(text: str) -> str:
    if len(text) <= TOOL_RESULT_LIMIT:
        return text
    return text[: TOOL_RESULT_LIMIT - len(TRUNCATION_MARKER)] + TRUNCATION_MARKER


_TYPES: dict[str, Callable[[Any], bool]] = {
    "string": lambda v: isinstance(v, str),
    "integer": lambda v: isinstance(v, int) and not isinstance(v, bool),
    "number": lambda v: isinstance(v, int | float) and not isinstance(v, bool),
    "object": lambda v: isinstance(v, dict),
}


def validate_arguments(schema: Mapping[str, Any], arguments: Any) -> str | None:
    """Small validator for the flat schemas used here; returns a reason or None."""
    if not isinstance(arguments, dict):
        return "arguments must be an object"
    properties: Mapping[str, Any] = schema.get("properties", {})
    for name in schema.get("required", []):
        if name not in arguments or arguments[name] is None:
            return f"'{name}' is required"
    if schema.get("additionalProperties") is False:
        for name in arguments:
            if name not in properties:
                return f"'{str(name)[:40]}' is not a known input"
    for name, value in arguments.items():
        spec = properties.get(name)
        if spec is None or value is None:
            continue
        check = _TYPES.get(spec.get("type", ""))
        if check and not check(value):
            return f"'{name}' must be a {spec['type']}"
        if "enum" in spec and value not in spec["enum"]:
            return f"'{name}' must be one of {', '.join(spec['enum'])}"
        if "maxLength" in spec and isinstance(value, str) and len(value) > spec["maxLength"]:
            return f"'{name}' is too long"
        if "minimum" in spec and isinstance(value, int | float) and value < spec["minimum"]:
            return f"'{name}' must be at least {spec['minimum']}"
        if "maximum" in spec and isinstance(value, int | float) and value > spec["maximum"]:
            return f"'{name}' must be at most {spec['maximum']}"
    return None


class ToolRegistry:
    def __init__(self, tools: list[Tool]) -> None:
        self._tools = {tool.name: tool for tool in tools}

    @property
    def tools(self) -> list[Tool]:
        return list(self._tools.values())

    def names(self) -> list[str]:
        return list(self._tools)

    def get(self, name: str) -> Tool | None:
        return self._tools.get(name)

    def definitions(self) -> list[dict[str, Any]]:
        return [tool.definition() for tool in self._tools.values()]

    async def run(self, name: str, arguments: Any, ctx: ToolContext) -> ToolResult:
        tool = self._tools.get(name)
        if tool is None:
            result = ToolResult("Unknown tool. Available tools: " + ", ".join(self._tools), is_error=True)
        elif (reason := validate_arguments(tool.input_schema, arguments)) is not None:
            result = ToolResult(INVALID_INPUT.format(reason=reason), is_error=True)
        else:
            if not tool.needs_authorization:
                # Defence in depth: public tools never see the caller's token.
                ctx = ToolContext(clients=ctx.clients, authorization=None)
            try:
                result = await tool.handler(dict(arguments), ctx)
            except Exception as exc:  # noqa: BLE001 - every failure becomes tool text
                log.warning("tool_failed", extra={"event": "tool_failed", "errorType": type(exc).__name__})
                result = ToolResult(TOOL_FAILED, is_error=True)
        request = context.current()
        if request is not None:
            status: int | str = result.upstream_status or ("error" if result.is_error else "ok")
            request.record_tool(name if tool else "unknown", status)
        return ToolResult(truncate(result.text), result.is_error, result.upstream_status)


def build_registry() -> ToolRegistry:
    from app.tools import districts, my_parcels, quote, track_parcel

    return ToolRegistry([track_parcel.TOOL, quote.TOOL, districts.TOOL, my_parcels.TOOL])
