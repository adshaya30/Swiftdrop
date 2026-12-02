"""Phase B: tool handlers against respx-mocked services (FR-AI-002, 004, 006, 007, 013)."""

from __future__ import annotations

import json
from collections.abc import AsyncIterator

import httpx
import pytest
import respx

from app import context
from app.clients import ReadOnlyViolation, ServiceClients
from app.config import Settings
from app.tools.my_parcels import NEEDS_LOGIN
from app.tools.registry import TOOL_RESULT_LIMIT, Tool, ToolContext, ToolRegistry, ToolResult, build_registry, truncate
from tests.conftest import PARCEL, PRICING, TRACKING
from tests.fixtures import (DISTRICTS, PII_VALUES, QUOTE_COLOMBO_KANDY_SMALL, TRACKING_NUMBER, TRACKING_VIEW,
                            clone, parcel_item, parcels_page)

TRACK_URL = f"{TRACKING}/api/v1/public/tracking/{TRACKING_NUMBER}"
DISTRICTS_URL = f"{PRICING}/api/v1/public/districts"
QUOTES_URL = f"{PRICING}/api/v1/public/quotes"
PARCELS_URL = f"{PARCEL}/api/v1/customer/parcels"
BEARER = "Bearer header.payload.signature"


@pytest.fixture
async def clients(settings: Settings) -> AsyncIterator[ServiceClients]:
    c = ServiceClients(settings)
    yield c
    await c.aclose()


@pytest.fixture
def registry() -> ToolRegistry:
    return build_registry()


async def run(registry: ToolRegistry, clients: ServiceClients, name: str, args: dict, auth: str | None = None) -> ToolResult:
    return await registry.run(name, args, ToolContext(clients=clients, authorization=auth))


# --- registry -------------------------------------------------------------------------------

@pytest.mark.req("FR-AI-009")
def test_registry_exposes_exactly_the_four_srs_tools(registry: ToolRegistry) -> None:
    assert registry.names() == ["track_parcel", "get_delivery_quote", "list_service_districts", "list_my_parcels"]
    for definition in registry.definitions():
        assert set(definition) == {"name", "description", "input_schema"}
        assert definition["input_schema"]["type"] == "object"
        assert definition["description"]


@pytest.mark.req("FR-AI-002")
async def test_unknown_tool_and_invalid_arguments_are_tool_errors(registry, clients) -> None:
    unknown = await run(registry, clients, "cancel_parcel", {})
    assert unknown.is_error and "Unknown tool" in unknown.text
    for args in ({}, {"trackingNumber": 5}, {"trackingNumber": "SD-1", "extra": 1}, "not-an-object"):
        result = await registry.run("track_parcel", args, ToolContext(clients=clients))
        assert result.is_error and result.text.startswith("The tool input was not valid")
    bad_enum = await run(registry, clients, "get_delivery_quote",
                         {"originDistrict": "Colombo", "destinationDistrict": "Kandy", "weightKg": 2, "size": "HUGE"})
    assert bad_enum.is_error and "must be one of" in bad_enum.text
    bad_limit = await run(registry, clients, "list_my_parcels", {"limit": 11}, BEARER)
    assert bad_limit.is_error and "at most 10" in bad_limit.text
    bool_weight = await run(registry, clients, "get_delivery_quote",
                            {"originDistrict": "Colombo", "destinationDistrict": "Kandy", "weightKg": True})
    assert bool_weight.is_error


@pytest.mark.req("FR-AI-002")
async def test_handler_exception_becomes_neutral_text_without_internals(clients) -> None:
    async def explode(_: dict, __: ToolContext) -> ToolResult:
        raise KeyError("http://tracking-service:8085/internal secret")

    registry = ToolRegistry([Tool("boom", "d", {"type": "object", "properties": {}}, explode)])
    result = await registry.run("boom", {}, ToolContext(clients=clients))
    assert result.is_error
    assert "KeyError" not in result.text and "http" not in result.text and "secret" not in result.text


@pytest.mark.req("FR-AI-007")
def test_truncation_at_4000_chars_with_marker() -> None:
    assert truncate("x" * TOOL_RESULT_LIMIT) == "x" * TOOL_RESULT_LIMIT
    long = truncate("y" * 10_000)
    assert len(long) == TOOL_RESULT_LIMIT
    assert long.endswith("[truncated: result shortened to 4000 characters]")


@pytest.mark.req("FR-AI-007")
async def test_registry_truncates_long_tool_results(clients) -> None:
    async def chatty(_: dict, __: ToolContext) -> ToolResult:
        return ToolResult("z" * 9000)

    registry = ToolRegistry([Tool("chatty", "d", {"type": "object", "properties": {}}, chatty)])
    result = await registry.run("chatty", {}, ToolContext(clients=clients))
    assert len(result.text) == TOOL_RESULT_LIMIT and "truncated" in result.text


@pytest.mark.req("FR-AI-006")
async def test_tool_calls_are_recorded_for_the_request_log(registry, clients) -> None:
    ctx = context.start_request("req-1")
    with respx.mock:
        respx.get(TRACK_URL).respond(404, json={"code": "NOT_FOUND"})
        await run(registry, clients, "track_parcel", {"trackingNumber": TRACKING_NUMBER})
    await run(registry, clients, "list_my_parcels", {})
    assert ctx.tools == [{"name": "track_parcel", "status": 404}, {"name": "list_my_parcels", "status": "error"}]


# --- track_parcel ---------------------------------------------------------------------------

@pytest.mark.req("FR-AI-002")
@respx.mock
async def test_track_parcel_success_with_utc_and_colombo_times(registry, clients) -> None:
    route = respx.get(TRACK_URL).respond(200, json=TRACKING_VIEW)
    context.start_request("trace-track")
    result = await run(registry, clients, "track_parcel", {"trackingNumber": "  sd-7k2m9qx4tb "}, auth=BEARER)
    assert not result.is_error
    data = json.loads(result.text)
    assert data["status"] == "IN_TRANSIT" and data["statusLabel"] == "In transit"
    assert data["updatedAt"] == {"utc": "2026-11-04T06:15:00Z", "colombo": "2026-11-04 11:45 (Asia/Colombo)"}
    assert data["origin"] == {"district": "Colombo", "zone": "Western"}
    assert [h["statusLabel"] for h in data["history"]] == ["Created", "Picked up", "In transit"]
    request = route.calls.last.request
    assert request.headers["X-Request-Id"] == "trace-track"
    assert "Authorization" not in request.headers  # public tool never forwards the token


@respx.mock
async def test_track_parcel_shows_failure_reason_label(registry, clients) -> None:
    view = clone(TRACKING_VIEW)
    view["status"] = "FAILED"
    view["history"].append({"status": "FAILED", "at": "2026-11-05T09:00:00Z", "failureReasonLabel": "Recipient unavailable"})
    respx.get(TRACK_URL).respond(200, json=view)
    data = json.loads((await run(registry, clients, "track_parcel", {"trackingNumber": TRACKING_NUMBER})).text)
    assert data["statusLabel"] == "Delivery failed"
    assert data["history"][-1]["failureReason"] == "Recipient unavailable"


@respx.mock
async def test_track_parcel_invalid_format_is_rejected_before_calling(registry, clients) -> None:
    route = respx.get(url__startswith=TRACKING).respond(200, json=TRACKING_VIEW)
    for bad in ("SD-123", "XX-7K2M9QX4TB", "SD-7K2M9QX4TU", "SD-7K2M9QX4TB/../x"):
        result = await run(registry, clients, "track_parcel", {"trackingNumber": bad})
        assert result.is_error and result.text.startswith("No parcel found for that number")
    assert not route.called


@respx.mock
async def test_track_parcel_404_says_no_parcel_found(registry, clients) -> None:
    respx.get(TRACK_URL).respond(404, json={"code": "NOT_FOUND"})
    result = await run(registry, clients, "track_parcel", {"trackingNumber": TRACKING_NUMBER})
    assert result.is_error and result.upstream_status == 404 and "No parcel found" in result.text


@pytest.mark.parametrize("failure", [
    httpx.ConnectError("refused"), httpx.ReadTimeout("slow"), httpx.ConnectTimeout("slow"),
])
@respx.mock
async def test_track_parcel_connection_problems_are_neutral(registry, clients, failure) -> None:
    respx.get(TRACK_URL).mock(side_effect=failure)
    result = await run(registry, clients, "track_parcel", {"trackingNumber": TRACKING_NUMBER})
    assert result.is_error and result.text.startswith("Could not retrieve that information")
    assert "tracking.test" not in result.text


@pytest.mark.parametrize("status", [500, 502, 503])
@respx.mock
async def test_track_parcel_5xx_is_neutral(registry, clients, status) -> None:
    respx.get(TRACK_URL).respond(status, text="java.lang.NullPointerException at com.swiftdrop")
    result = await run(registry, clients, "track_parcel", {"trackingNumber": TRACKING_NUMBER})
    assert result.is_error and result.upstream_status == status
    assert "java" not in result.text


@respx.mock
async def test_track_parcel_unexpected_body_is_neutral(registry, clients) -> None:
    respx.get(TRACK_URL).respond(200, text="<html>")
    result = await run(registry, clients, "track_parcel", {"trackingNumber": TRACKING_NUMBER})
    assert result.is_error and "Could not retrieve" in result.text


def test_timeouts_follow_nfr_rel_006(settings: Settings) -> None:
    clients = ServiceClients(settings)
    timeout = clients._http.timeout
    assert (timeout.connect, timeout.read) == (5.0, 10.0)


# --- list_service_districts -----------------------------------------------------------------

@pytest.mark.req("FR-AI-004")
@respx.mock
async def test_list_service_districts_returns_zones_sizes_and_max_weight(registry, clients) -> None:
    route = respx.get(DISTRICTS_URL).respond(200, json=DISTRICTS)
    data = json.loads((await run(registry, clients, "list_service_districts", {})).text)
    assert data["maxWeightKg"] == "25.00"
    assert data["districtCount"] == 5
    assert {"zone": "Central", "districts": ["Kandy (KANDY)", "Nuwara Eliya (NUWARA_ELIYA)"]} in data["zones"]
    assert data["sizes"][1] == {"size": "MEDIUM", "surcharge": "LKR 150.00", "maxDimensions": "50 x 40 x 30 cm"}
    await run(registry, clients, "list_service_districts", {})
    assert route.call_count == 1  # short in-memory cache


@respx.mock
async def test_list_service_districts_failure(registry, clients) -> None:
    respx.get(DISTRICTS_URL).respond(503)
    result = await run(registry, clients, "list_service_districts", {})
    assert result.is_error and "Could not retrieve the list" in result.text


@respx.mock
async def test_list_service_districts_malformed_body(registry, clients) -> None:
    respx.get(DISTRICTS_URL).respond(200, json={"districts": []})
    assert (await run(registry, clients, "list_service_districts", {})).is_error


# --- get_delivery_quote ---------------------------------------------------------------------

def quote_args(**overrides) -> dict:
    args = {"originDistrict": "Colombo", "destinationDistrict": "Kandy", "weightKg": 2}
    args.update(overrides)
    return args


@pytest.mark.req("FR-AI-004")
@pytest.mark.req("FR-AI-012")
@respx.mock
async def test_quote_success_assumes_small_and_formats_lkr(registry, clients) -> None:
    respx.get(DISTRICTS_URL).respond(200, json=DISTRICTS)
    route = respx.post(QUOTES_URL).respond(200, json=QUOTE_COLOMBO_KANDY_SMALL)
    result = await run(registry, clients, "get_delivery_quote", quote_args())
    data = json.loads(result.text)
    assert data["total"] == "LKR 650.00"
    assert (data["baseFee"], data["weightFee"], data["sizeSurcharge"]) == ("LKR 500.00", "LKR 150.00", "LKR 0.00")
    assert data["size"] == "SMALL" and data["sizeAssumed"] is True
    assert json.loads(route.calls.last.request.content) == {
        "originDistrictCode": "COLOMBO", "destinationDistrictCode": "KANDY", "weightKg": 2.0, "size": "SMALL"}


@pytest.mark.req("FR-AI-004")
@pytest.mark.parametrize("name,code", [("Nuwara Eliya", "NUWARA_ELIYA"), ("nuwara-eliya", "NUWARA_ELIYA"),
                                       ("NUWARA_ELIYA", "NUWARA_ELIYA"), ("  kandy ", "KANDY")])
@respx.mock
async def test_quote_district_name_or_code_is_normalised(registry, clients, name, code) -> None:
    respx.get(DISTRICTS_URL).respond(200, json=DISTRICTS)
    route = respx.post(QUOTES_URL).respond(200, json=QUOTE_COLOMBO_KANDY_SMALL)
    await run(registry, clients, "get_delivery_quote", quote_args(destinationDistrict=name, size="MEDIUM"))
    sent = json.loads(route.calls.last.request.content)
    assert sent["destinationDistrictCode"] == code and sent["size"] == "MEDIUM"


@pytest.mark.req("FR-AI-004")
@respx.mock
async def test_quote_unknown_district_lists_valid_districts(registry, clients) -> None:
    respx.get(DISTRICTS_URL).respond(200, json=DISTRICTS)
    quotes = respx.post(QUOTES_URL)
    result = await run(registry, clients, "get_delivery_quote", quote_args(originDistrict="Atlantis"))
    assert result.is_error
    assert "Unknown origin district 'Atlantis'" in result.text
    assert "Colombo, Gampaha, Jaffna, Kandy, Nuwara Eliya" in result.text
    assert not quotes.called


@pytest.mark.req("FR-AI-004")
@respx.mock
async def test_quote_weight_above_max_from_endpoint_states_the_limit(registry, clients) -> None:
    respx.get(DISTRICTS_URL).respond(200, json=DISTRICTS)  # maxWeightKg 25, not 30
    quotes = respx.post(QUOTES_URL)
    over = await run(registry, clients, "get_delivery_quote", quote_args(weightKg=26))
    assert over.is_error and "maximum parcel weight is 25.00 kg" in over.text
    assert not quotes.called
    quotes.respond(200, json=QUOTE_COLOMBO_KANDY_SMALL)
    assert not (await run(registry, clients, "get_delivery_quote", quote_args(weightKg=25))).is_error


@respx.mock
async def test_quote_weight_rules(registry, clients) -> None:
    respx.get(DISTRICTS_URL).respond(200, json=DISTRICTS)
    respx.post(QUOTES_URL).respond(200, json=QUOTE_COLOMBO_KANDY_SMALL)
    assert "at least 0.01" in (await run(registry, clients, "get_delivery_quote", quote_args(weightKg=0))).text
    assert "two decimal" in (await run(registry, clients, "get_delivery_quote", quote_args(weightKg=2.005))).text
    assert not (await run(registry, clients, "get_delivery_quote", quote_args(weightKg=2.25))).is_error


@pytest.mark.req("FR-AI-004")
@respx.mock
async def test_quote_districts_failure_does_not_guess(registry, clients) -> None:
    respx.get(DISTRICTS_URL).mock(side_effect=httpx.ConnectError("down"))
    quotes = respx.post(QUOTES_URL)
    result = await run(registry, clients, "get_delivery_quote", quote_args())
    assert result.is_error and "Could not retrieve pricing information" in result.text
    assert not quotes.called


@pytest.mark.parametrize("code,expected", [("ZONE_NOT_SERVICEABLE", "zone not serviceable"),
                                           ("PRICING_NOT_CONFIGURED", "No price is configured")])
@respx.mock
async def test_quote_422_errors_are_readable(registry, clients, code, expected) -> None:
    respx.get(DISTRICTS_URL).respond(200, json=DISTRICTS)
    respx.post(QUOTES_URL).respond(422, json={"code": code, "status": 422})
    result = await run(registry, clients, "get_delivery_quote", quote_args())
    assert result.is_error and expected in result.text and result.upstream_status == 422


@respx.mock
async def test_quote_400_and_5xx(registry, clients) -> None:
    respx.get(DISTRICTS_URL).respond(200, json=DISTRICTS)
    quotes = respx.post(QUOTES_URL)
    quotes.respond(400, json={"code": "VALIDATION_ERROR"})
    rejected = await run(registry, clients, "get_delivery_quote", quote_args())
    assert rejected.is_error and "0.01 to 25.00 kg" in rejected.text
    quotes.respond(500)
    assert "Could not retrieve pricing" in (await run(registry, clients, "get_delivery_quote", quote_args())).text
    quotes.respond(404, json={})
    assert (await run(registry, clients, "get_delivery_quote", quote_args())).is_error


# --- list_my_parcels ------------------------------------------------------------------------

@pytest.mark.req("FR-AI-006")
@pytest.mark.parametrize("auth", [None, "", "Basic dXNlcjpwYXNz", "Bearer "])
@respx.mock
async def test_my_parcels_without_bearer_token_needs_login(registry, clients, auth) -> None:
    route = respx.get(url__startswith=PARCELS_URL)
    result = await run(registry, clients, "list_my_parcels", {}, auth)
    assert result.is_error and result.text == NEEDS_LOGIN
    assert not route.called


@pytest.mark.req("FR-AI-006")
@pytest.mark.parametrize("status", [401, 403])
@respx.mock
async def test_my_parcels_rbac_rejection_needs_login(registry, clients, status) -> None:
    respx.get(url__startswith=PARCELS_URL).respond(status, json={"code": "ACCESS_DENIED"})
    result = await run(registry, clients, "list_my_parcels", {}, BEARER)
    assert result.text == NEEDS_LOGIN and result.upstream_status == status


@pytest.mark.req("FR-AI-006")
@respx.mock
async def test_my_parcels_forwards_token_and_projects_a_pii_free_whitelist(registry, clients) -> None:
    route = respx.get(url__startswith=PARCELS_URL).respond(200, json=parcels_page([parcel_item(), parcel_item(status="DELIVERED")]))
    result = await run(registry, clients, "list_my_parcels", {"status": "CREATED", "limit": 3}, BEARER)
    request = route.calls.last.request
    assert request.headers["Authorization"] == BEARER
    assert dict(request.url.params) == {"page": "0", "size": "3", "sort": "createdAt,desc", "status": "CREATED"}
    for value in PII_VALUES:
        assert value not in result.text, f"personal data leaked: {value}"
    for forbidden_key in ("contactName", "contactPhone", "addressLine1", "postalCode", "contactEmail",
                          "deliveryInstructions", "description", "city"):
        assert forbidden_key not in result.text
    data = json.loads(result.text)
    assert data["parcels"][0] == {
        "trackingNumber": TRACKING_NUMBER, "status": "CREATED", "statusLabel": "Created",
        "createdAt": {"utc": "2026-11-04T00:00:00Z", "colombo": "2026-11-04 05:30 (Asia/Colombo)"},
        "from": "Colombo", "to": "Kandy", "weightKg": 2.0, "size": "SMALL", "fee": "LKR 650.00"}


@respx.mock
async def test_my_parcels_empty_and_failures(registry, clients) -> None:
    route = respx.get(url__startswith=PARCELS_URL)
    route.respond(200, json=parcels_page([]))
    assert json.loads((await run(registry, clients, "list_my_parcels", {}, BEARER)).text)["message"] == "No parcels found."
    route.respond(502)
    assert "Could not retrieve" in (await run(registry, clients, "list_my_parcels", {}, BEARER)).text
    route.respond(404, json={})
    assert (await run(registry, clients, "list_my_parcels", {}, BEARER)).is_error
    route.mock(side_effect=httpx.ReadTimeout("slow"))
    assert (await run(registry, clients, "list_my_parcels", {}, BEARER)).is_error


@respx.mock
async def test_authorization_reaches_only_parcel_service(registry, clients) -> None:
    track = respx.get(TRACK_URL).respond(200, json=TRACKING_VIEW)
    districts = respx.get(DISTRICTS_URL).respond(200, json=DISTRICTS)
    quotes = respx.post(QUOTES_URL).respond(200, json=QUOTE_COLOMBO_KANDY_SMALL)
    await run(registry, clients, "track_parcel", {"trackingNumber": TRACKING_NUMBER}, BEARER)
    await run(registry, clients, "get_delivery_quote", quote_args(), BEARER)
    for route in (track, districts, quotes):
        assert all("Authorization" not in call.request.headers for call in route.calls)


# --- read-only by construction ---------------------------------------------------------------

@pytest.mark.req("FR-AI-005")
async def test_clients_refuse_any_write_call(clients) -> None:
    for method, path in (("PUT", "/api/v1/public/quotes"), ("POST", "/api/v1/customer/parcels"),
                         ("POST", "/api/v1/customer/parcels/1/cancel"), ("DELETE", "/api/v1/x"), ("PATCH", "/x")):
        with pytest.raises(ReadOnlyViolation):
            await clients._request(method, PRICING, path)


@pytest.mark.req("FR-AI-005")
@respx.mock(assert_all_called=False)
async def test_every_tool_call_is_a_get_or_the_public_quote_post(registry, clients, respx_mock) -> None:
    respx_mock.get(TRACK_URL).respond(200, json=TRACKING_VIEW)
    respx_mock.get(DISTRICTS_URL).respond(200, json=DISTRICTS)
    respx_mock.post(QUOTES_URL).respond(200, json=QUOTE_COLOMBO_KANDY_SMALL)
    respx_mock.get(url__startswith=PARCELS_URL).respond(200, json=parcels_page())
    await run(registry, clients, "track_parcel", {"trackingNumber": TRACKING_NUMBER})
    await run(registry, clients, "list_service_districts", {})
    await run(registry, clients, "get_delivery_quote", quote_args())
    await run(registry, clients, "list_my_parcels", {}, BEARER)
    calls = [(c.request.method, c.request.url.path) for c in respx_mock.calls]
    assert len(calls) >= 4
    for method, path in calls:
        assert method == "GET" or (method, path) == ("POST", "/api/v1/public/quotes")
