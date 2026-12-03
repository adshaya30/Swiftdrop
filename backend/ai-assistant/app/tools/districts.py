"""list_service_districts (SRS 11.3) and the district lookup shared with the quote tool.

maxWeightKg always comes from GET /public/districts (FR-AI-004, BR-10); it is never
hard-coded here.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from decimal import Decimal
from typing import Any

from app.clients import UpstreamError
from app.tools.common import format_lkr, to_decimal
from app.tools.registry import Tool, ToolContext, ToolResult

COULD_NOT_RETRIEVE_DISTRICTS = "Could not retrieve the list of service districts right now."


@dataclass(frozen=True)
class District:
    code: str
    name: str
    zone_code: str | None
    zone_name: str | None


@dataclass(frozen=True)
class ServiceArea:
    max_weight_kg: Decimal
    districts: list[District]
    sizes: list[dict[str, Any]]

    def resolve(self, value: str) -> District | None:
        """Name or code, case-insensitive, spaces to underscores ("Nuwara Eliya" -> NUWARA_ELIYA)."""
        key = normalise_district(value)
        for district in self.districts:
            if key in (district.code.upper(), normalise_district(district.name)):
                return district
        return None

    def names(self) -> list[str]:
        return sorted(d.name for d in self.districts)


def normalise_district(value: str) -> str:
    return re.sub(r"[\s\-]+", "_", value.strip()).upper()


class AreaUnavailable(Exception):
    def __init__(self, status: int | None) -> None:
        super().__init__("districts unavailable")
        self.status = status


async def load_service_area(ctx: ToolContext) -> ServiceArea:
    try:
        response = await ctx.clients.get_districts()
    except UpstreamError as exc:
        raise AreaUnavailable(exc.status) from None
    body = response.body
    if response.status != 200 or not isinstance(body, dict):
        raise AreaUnavailable(response.status)
    max_weight = to_decimal(body.get("maxWeightKg"))
    raw_districts = body.get("districts")
    if max_weight is None or not isinstance(raw_districts, list):
        raise AreaUnavailable(response.status)
    districts = [
        District(str(d["code"]), str(d.get("name") or d["code"]), d.get("zoneCode"), d.get("zoneName"))
        for d in raw_districts
        if isinstance(d, dict) and d.get("code")
    ]
    sizes = [s for s in body.get("sizes") or [] if isinstance(s, dict)]
    return ServiceArea(max_weight, districts, sizes)


async def handle(_: dict[str, Any], ctx: ToolContext) -> ToolResult:
    try:
        area = await load_service_area(ctx)
    except AreaUnavailable as exc:
        return ToolResult(COULD_NOT_RETRIEVE_DISTRICTS, is_error=True, upstream_status=exc.status)

    zones: dict[str, list[str]] = {}
    for district in area.districts:
        zones.setdefault(district.zone_name or "Other", []).append(f"{district.name} ({district.code})")
    result = {
        "maxWeightKg": f"{area.max_weight_kg:.2f}",
        "districtCount": len(area.districts),
        "zones": [{"zone": zone, "districts": names} for zone, names in zones.items()],
        "sizes": [
            {"size": s.get("size"), "surcharge": format_lkr(s.get("surcharge")), "maxDimensions": s.get("description")}
            for s in area.sizes
        ],
    }
    return ToolResult(json.dumps(result, ensure_ascii=False), upstream_status=200)


TOOL = Tool(
    name="list_service_districts",
    description=(
        "List the districts SwiftDrop delivers to, grouped by zone, with the parcel sizes "
        "(SMALL, MEDIUM, LARGE), their surcharges and maximum dimensions, and the maximum "
        "parcel weight in kg. No input."
    ),
    input_schema={"type": "object", "properties": {}, "additionalProperties": False},
    handler=handle,
)
