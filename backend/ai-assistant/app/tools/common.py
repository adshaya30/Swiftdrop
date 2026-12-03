"""Formatting helpers shared by the tools (SRS 7.2: UTC timestamps, LKR with two decimals)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
from typing import Any

try:
    from zoneinfo import ZoneInfo

    COLOMBO: Any = ZoneInfo("Asia/Colombo")
except Exception:  # pragma: no cover - tzdata missing; Colombo has no DST, so the fixed offset is exact
    COLOMBO = timezone(timedelta(hours=5, minutes=30), "Asia/Colombo")

# SRS 6.2 parcel statuses and labels.
STATUS_LABELS = {
    "CREATED": "Created",
    "PICKED_UP": "Picked up",
    "IN_TRANSIT": "In transit",
    "OUT_FOR_DELIVERY": "Out for delivery",
    "DELIVERED": "Delivered",
    "FAILED": "Delivery failed",
    "CANCELLED": "Cancelled",
}

COULD_NOT_RETRIEVE = "Could not retrieve that information right now. Please try again later."


def status_label(status: Any) -> str:
    return STATUS_LABELS.get(str(status), str(status))


def format_time(value: Any) -> dict[str, str] | None:
    """ISO UTC plus Asia/Colombo local time (the SRS display zone)."""
    if not isinstance(value, str) or not value:
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=UTC)
    utc = parsed.astimezone(UTC)
    return {
        "utc": utc.isoformat().replace("+00:00", "Z"),
        "colombo": utc.astimezone(COLOMBO).strftime("%Y-%m-%d %H:%M") + " (Asia/Colombo)",
    }


def to_decimal(value: Any) -> Decimal | None:
    if isinstance(value, bool) or value is None:
        return None
    try:
        result = Decimal(str(value))
    except (InvalidOperation, ValueError):
        return None
    return result if result.is_finite() else None


def format_lkr(value: Any) -> str | None:
    """FR-AI-012: prices as "LKR 650.00"."""
    amount = to_decimal(value)
    if amount is None:
        return None
    return f"LKR {amount.quantize(Decimal('0.01')):,.2f}"
