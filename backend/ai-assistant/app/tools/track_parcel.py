"""track_parcel (SRS 11.3): public tracking view by tracking number, no auth.

The tracking-service public view is already BR-20 safe; this tool still copies only
the documented fields, so nothing else can reach the model.
"""

from __future__ import annotations

import json
import re
from typing import Any

from app.clients import UpstreamError
from app.tools.common import COULD_NOT_RETRIEVE, format_time, status_label
from app.tools.registry import Tool, ToolContext, ToolResult

# BR-11: SD- followed by 10 Crockford base32 characters.
TRACKING_NUMBER = re.compile(r"^SD-[0-9A-HJKMNP-TV-Z]{10}$")
NOT_FOUND = ("No parcel found for that number. SwiftDrop tracking numbers look like "
             "SD- followed by 10 letters and digits, for example SD-7K2M9QX4TB.")


def normalise(value: str) -> str:
    return value.strip().upper()


def _location(value: Any) -> dict[str, Any] | None:
    if not isinstance(value, dict):
        return None
    return {"district": value.get("districtName"), "zone": value.get("zoneName")}


async def handle(arguments: dict[str, Any], ctx: ToolContext) -> ToolResult:
    number = normalise(arguments["trackingNumber"])
    if not TRACKING_NUMBER.fullmatch(number):
        # Validated before any call; malformed and unknown numbers read the same.
        return ToolResult(NOT_FOUND, is_error=True)
    try:
        response = await ctx.clients.get_tracking(number)
    except UpstreamError as exc:
        return ToolResult(COULD_NOT_RETRIEVE, is_error=True, upstream_status=exc.status)
    if response.status == 404:
        return ToolResult(NOT_FOUND, is_error=True, upstream_status=404)
    if response.status != 200 or not isinstance(response.body, dict):
        return ToolResult(COULD_NOT_RETRIEVE, is_error=True, upstream_status=response.status)

    body = response.body
    history = []
    for entry in body.get("history") or []:
        if not isinstance(entry, dict):
            continue
        item: dict[str, Any] = {
            "status": entry.get("status"),
            "statusLabel": status_label(entry.get("status")),
            "at": format_time(entry.get("at")),
        }
        if entry.get("failureReasonLabel"):
            item["failureReason"] = entry["failureReasonLabel"]
        history.append(item)

    result = {
        "trackingNumber": body.get("trackingNumber", number),
        "status": body.get("status"),
        "statusLabel": status_label(body.get("status")),
        "origin": _location(body.get("origin")),
        "destination": _location(body.get("destination")),
        "createdAt": format_time(body.get("createdAt")),
        "updatedAt": format_time(body.get("updatedAt")),
        "history": history,
    }
    return ToolResult(json.dumps(result, ensure_ascii=False), upstream_status=200)


TOOL = Tool(
    name="track_parcel",
    description=(
        "Get the current status and status history of a SwiftDrop parcel by its tracking number "
        "(format SD- followed by 10 letters and digits, e.g. SD-7K2M9QX4TB). Returns the public "
        "tracking view: status, origin and destination district, created and last-updated times "
        "(UTC and Asia/Colombo) and the history. No login needed."
    ),
    input_schema={
        "type": "object",
        "properties": {
            "trackingNumber": {
                "type": "string",
                "description": "The tracking number, e.g. SD-7K2M9QX4TB.",
                "maxLength": 40,
            },
        },
        "required": ["trackingNumber"],
        "additionalProperties": False,
    },
    handler=handle,
)
