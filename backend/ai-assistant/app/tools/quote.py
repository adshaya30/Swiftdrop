"""get_delivery_quote (SRS 11.3, FR-AI-004): fee in LKR from pricing-service.

Districts are resolved by name or code against GET /public/districts; the weight is
checked against maxWeightKg from the same response (never hard-coded). The quote
itself is the read-only POST /api/v1/public/quotes.
"""

from __future__ import annotations

import json
from decimal import Decimal
from typing import Any

from app.clients import UpstreamError
from app.tools.common import COULD_NOT_RETRIEVE, format_lkr, to_decimal
from app.tools.districts import AreaUnavailable, load_service_area
from app.tools.registry import Tool, ToolContext, ToolResult

SIZES = ("SMALL", "MEDIUM", "LARGE")
MIN_WEIGHT = Decimal("0.01")
NO_PRICE = "Could not retrieve pricing information right now, so no price can be given."
QUOTE_ERRORS = {
    "ZONE_NOT_SERVICEABLE": "SwiftDrop does not deliver between these districts at the moment (zone not serviceable).",
    "PRICING_NOT_CONFIGURED": "No price is configured for this route yet, so no quote can be given.",
}


def _zone_name(zone: Any) -> str | None:
    return zone.get("name") if isinstance(zone, dict) else None


async def handle(arguments: dict[str, Any], ctx: ToolContext) -> ToolResult:
    try:
        area = await load_service_area(ctx)
    except AreaUnavailable as exc:
        # Without the districts list neither the districts nor the weight limit are known: do not guess.
        return ToolResult(NO_PRICE, is_error=True, upstream_status=exc.status)

    resolved = {}
    for key in ("originDistrict", "destinationDistrict"):
        district = area.resolve(arguments[key])
        if district is None:
            label = "origin" if key == "originDistrict" else "destination"
            return ToolResult(
                f"Unknown {label} district '{arguments[key][:60]}'. Valid districts: {', '.join(area.names())}.",
                is_error=True,
            )
        resolved[key] = district

    weight = to_decimal(arguments["weightKg"])
    if weight is None or weight < MIN_WEIGHT:
        return ToolResult("The weight must be at least 0.01 kg.", is_error=True)
    if weight.as_tuple().exponent < -2 and weight != weight.quantize(Decimal("0.01")):
        return ToolResult("The weight can have at most two decimal places (for example 2.25 kg).", is_error=True)
    if weight > area.max_weight_kg:
        # FR-AI-004: tell the user the limit read from the districts endpoint.
        return ToolResult(
            f"The maximum parcel weight is {area.max_weight_kg:.2f} kg; {weight.normalize():f} kg is above the limit.",
            is_error=True,
        )

    size_given = arguments.get("size")
    size = size_given or "SMALL"
    request = {
        "originDistrictCode": resolved["originDistrict"].code,
        "destinationDistrictCode": resolved["destinationDistrict"].code,
        "weightKg": float(weight.quantize(Decimal("0.01"))),
        "size": size,
    }
    try:
        response = await ctx.clients.post_quote(request)
    except UpstreamError as exc:
        return ToolResult(NO_PRICE, is_error=True, upstream_status=exc.status)

    body = response.body if isinstance(response.body, dict) else {}
    if response.status == 422:
        message = QUOTE_ERRORS.get(str(body.get("code")), NO_PRICE)
        return ToolResult(message, is_error=True, upstream_status=422)
    if response.status == 400:
        return ToolResult(
            f"The pricing service rejected the request. Check the weight (0.01 to {area.max_weight_kg:.2f} kg, "
            "two decimals at most) and the size (SMALL, MEDIUM or LARGE).",
            is_error=True, upstream_status=400,
        )
    if response.status != 200 or format_lkr(body.get("total")) is None:
        return ToolResult(COULD_NOT_RETRIEVE, is_error=True, upstream_status=response.status)

    origin, destination = resolved["originDistrict"], resolved["destinationDistrict"]
    result = {
        "origin": {"district": origin.name, "zone": _zone_name(body.get("originZone")) or origin.zone_name},
        "destination": {"district": destination.name,
                        "zone": _zone_name(body.get("destinationZone")) or destination.zone_name},
        "weightKg": f"{weight:.2f}",
        "size": size,
        # FR-AI-004: if the size was not given SMALL is assumed, and the reply must say so.
        "sizeAssumed": size_given is None,
        "currency": body.get("currency", "LKR"),
        "baseFee": format_lkr(body.get("baseFee")),
        "weightFee": format_lkr(body.get("weightFee")),
        "sizeSurcharge": format_lkr(body.get("sizeSurcharge")),
        "discount": format_lkr(body.get("discountAmount")),
        "total": format_lkr(body.get("total")),
    }
    return ToolResult(json.dumps(result, ensure_ascii=False), upstream_status=200)


TOOL = Tool(
    name="get_delivery_quote",
    description=(
        "Get the delivery fee in LKR for a parcel. Needs the origin district, the destination "
        "district (name or code, e.g. 'Colombo', 'Nuwara Eliya', 'KANDY') and the weight in kg "
        "(at least 0.01, at most two decimals; the maximum comes from list_service_districts). "
        "Size is SMALL, MEDIUM or LARGE; if the user did not give one, leave it out and SMALL is "
        "assumed. Never guess the origin district: ask the user."
    ),
    input_schema={
        "type": "object",
        "properties": {
            "originDistrict": {"type": "string", "description": "District the parcel is sent from.", "maxLength": 60},
            "destinationDistrict": {"type": "string", "description": "District the parcel is sent to.",
                                    "maxLength": 60},
            "weightKg": {"type": "number", "description": "Weight in kg, e.g. 2 or 2.5."},
            "size": {"type": "string", "enum": list(SIZES), "description": "Parcel size; default SMALL."},
        },
        "required": ["originDistrict", "destinationDistrict", "weightKg"],
        "additionalProperties": False,
    },
    handler=handle,
)
