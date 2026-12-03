"""FR-AI-012 and SRS 7.2: prices as "LKR amount", times in UTC plus Asia/Colombo."""

from __future__ import annotations

import pytest

from app.tools.common import format_lkr, format_time, status_label, to_decimal


@pytest.mark.req("FR-AI-012")
@pytest.mark.parametrize("value,expected", [
    ("650.00", "LKR 650.00"),
    (650, "LKR 650.00"),
    (1234.5, "LKR 1,234.50"),
    ("1000000", "LKR 1,000,000.00"),
])
def test_format_lkr_uses_the_lkr_prefix_and_two_decimals(value: object, expected: str) -> None:
    assert format_lkr(value) == expected


@pytest.mark.req("FR-AI-012")
@pytest.mark.parametrize("value", [None, True, "abc", "NaN", "Infinity", [], {}])
def test_format_lkr_rejects_values_that_are_not_amounts(value: object) -> None:
    assert format_lkr(value) is None
    assert to_decimal(value) is None


@pytest.mark.req("FR-AI-002")
def test_format_time_gives_utc_and_colombo_local_time() -> None:
    assert format_time("2026-11-04T00:00:00Z") == {
        "utc": "2026-11-04T00:00:00Z",
        "colombo": "2026-11-04 05:30 (Asia/Colombo)",
    }
    # An offset is converted to UTC; a naive value is taken as UTC.
    assert format_time("2026-11-04T05:30:00+05:30")["utc"] == "2026-11-04T00:00:00Z"
    assert format_time("2026-11-04T00:00:00")["colombo"] == "2026-11-04 05:30 (Asia/Colombo)"


@pytest.mark.req("FR-AI-002")
@pytest.mark.parametrize("value", [None, "", "yesterday", 12345])
def test_format_time_ignores_invalid_values(value: object) -> None:
    assert format_time(value) is None


@pytest.mark.req("FR-AI-002")
def test_status_label_maps_known_statuses_and_passes_unknown_through() -> None:
    assert status_label("OUT_FOR_DELIVERY") == "Out for delivery"
    assert status_label("NEW_STATUS") == "NEW_STATUS"
