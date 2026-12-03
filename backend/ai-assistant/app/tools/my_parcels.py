"""list_my_parcels (SRS 11.3): the logged-in customer's recent parcels.

The caller's Authorization header is forwarded to parcel-service, whose RBAC decides
(the JWT is never decoded here). parcel-service returns ParcelDetailDto items that
contain personal data, so every item is projected to a whitelist before it can reach
the model (FR-AI-006, BR-20): no names, phones, emails, addresses, postal codes,
delivery instructions or descriptions.
"""

from __future__ import annotations

import json
from typing import Any

from app.clients import UpstreamError
from app.tools.common import COULD_NOT_RETRIEVE, STATUS_LABELS, format_lkr, format_time, status_label
from app.tools.registry import Tool, ToolContext, ToolResult

NEEDS_LOGIN = "This needs a customer login"


def _district(section: Any) -> str | None:
    return section.get("districtName") if isinstance(section, dict) else None


def project(item: dict[str, Any]) -> dict[str, Any]:
    """The whitelist: the only parcel fields the assistant ever sees."""
    parcel = item.get("parcel") if isinstance(item.get("parcel"), dict) else {}
    fee = item.get("fee") if isinstance(item.get("fee"), dict) else {}
    return {
        "trackingNumber": item.get("trackingNumber"),
        "status": item.get("status"),
        "statusLabel": status_label(item.get("status")),
        "createdAt": format_time(item.get("createdAt")),
        "from": _district(item.get("pickup")),
        "to": _district(item.get("dropoff")),
        "weightKg": parcel.get("weightKg"),
        "size": parcel.get("size"),
        "fee": format_lkr(fee.get("total")),
    }


async def handle(arguments: dict[str, Any], ctx: ToolContext) -> ToolResult:
    authorization = ctx.authorization
    if not authorization or not authorization.startswith("Bearer ") or len(authorization) <= len("Bearer "):
        return ToolResult(NEEDS_LOGIN, is_error=True)
    limit = arguments.get("limit") or 5
    try:
        response = await ctx.clients.get_customer_parcels(authorization, size=limit, status=arguments.get("status"))
    except UpstreamError as exc:
        return ToolResult(COULD_NOT_RETRIEVE, is_error=True, upstream_status=exc.status)
    if response.status in (401, 403):
        return ToolResult(NEEDS_LOGIN, is_error=True, upstream_status=response.status)
    body = response.body
    if response.status != 200 or not isinstance(body, dict) or not isinstance(body.get("items"), list):
        return ToolResult(COULD_NOT_RETRIEVE, is_error=True, upstream_status=response.status)

    parcels = [project(item) for item in body["items"][:limit] if isinstance(item, dict)]
    result: dict[str, Any] = {"totalParcels": body.get("totalItems", len(parcels)), "shown": len(parcels),
                              "parcels": parcels}
    if not parcels:
        result["message"] = "No parcels found."
    return ToolResult(json.dumps(result, ensure_ascii=False), upstream_status=200)


TOOL = Tool(
    name="list_my_parcels",
    description=(
        "List the logged-in customer's most recent parcels (tracking number, status, created "
        "time, from and to district, weight, size, fee). Optional status filter and limit "
        "(1-10, default 5). Needs a customer login; without one it answers 'This needs a "
        "customer login'."
    ),
    input_schema={
        "type": "object",
        "properties": {
            "status": {"type": "string", "enum": list(STATUS_LABELS), "description": "Only parcels in this status."},
            "limit": {"type": "integer", "minimum": 1, "maximum": 10, "description": "How many parcels, 1-10."},
        },
        "additionalProperties": False,
    },
    handler=handle,
    needs_authorization=True,
)
