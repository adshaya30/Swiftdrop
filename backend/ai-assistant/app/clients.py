"""httpx calls to tracking-, pricing- and parcel-service (SRS 3.3, 11.1).

Read-only by construction: the only methods are GETs plus the public quote POST,
and `_request` refuses anything else (SRS 11: the assistant can never create,
change or cancel anything). Timeouts follow NFR-REL-006 (connect 5 s, read 10 s),
X-Request-Id is propagated, and connection errors, timeouts and 5xx become
UpstreamError so the tools can answer with a neutral "could not retrieve" text.
"""

from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Any
from urllib.parse import quote

import httpx

from app.config import Settings
from app.context import REQUEST_ID_HEADER, current_request_id

TRACKING_PATH = "/api/v1/public/tracking/{number}"
DISTRICTS_PATH = "/api/v1/public/districts"
QUOTES_PATH = "/api/v1/public/quotes"
CUSTOMER_PARCELS_PATH = "/api/v1/customer/parcels"

# The one non-GET call the assistant may make: the read-only public quote.
ALLOWED_POST_PATHS = frozenset({QUOTES_PATH})
DISTRICTS_CACHE_SECONDS = 300.0


class UpstreamError(Exception):
    """Connection failure, timeout or 5xx from a SwiftDrop service."""

    def __init__(self, status: int | None = None) -> None:
        super().__init__("upstream unavailable")
        self.status = status


class ReadOnlyViolation(RuntimeError):
    """A write call was attempted; never allowed for the assistant."""


@dataclass(frozen=True)
class UpstreamResponse:
    status: int
    body: Any


class ServiceClients:
    def __init__(self, settings: Settings, http: httpx.AsyncClient | None = None) -> None:
        self._settings = settings
        self._http = http or httpx.AsyncClient(
            timeout=httpx.Timeout(settings.read_timeout_seconds, connect=settings.connect_timeout_seconds),
            follow_redirects=False,
        )
        self._districts: tuple[float, UpstreamResponse] | None = None

    async def aclose(self) -> None:
        await self._http.aclose()

    async def _request(self, method: str, base: str, path: str, *, params: dict[str, Any] | None = None,
                       json: Any = None, authorization: str | None = None) -> UpstreamResponse:
        if method != "GET" and not (method == "POST" and path in ALLOWED_POST_PATHS):
            raise ReadOnlyViolation(f"{method} {path} is not allowed")
        headers = {"Accept": "application/json"}
        request_id = current_request_id()
        if request_id:
            headers[REQUEST_ID_HEADER] = request_id
        if authorization:
            headers["Authorization"] = authorization
        try:
            response = await self._http.request(method, base + path, params=params, json=json, headers=headers)
        except httpx.HTTPError:
            raise UpstreamError() from None
        if response.status_code >= 500:
            raise UpstreamError(response.status_code)
        try:
            body = response.json()
        except ValueError:
            body = None
        return UpstreamResponse(response.status_code, body)

    async def get_tracking(self, tracking_number: str) -> UpstreamResponse:
        path = TRACKING_PATH.format(number=quote(tracking_number, safe=""))
        return await self._request("GET", self._settings.tracking_service_url, path)

    async def get_districts(self) -> UpstreamResponse:
        """Districts, sizes and maxWeightKg, cached briefly (the data changes rarely)."""
        now = time.monotonic()
        if self._districts and now - self._districts[0] < DISTRICTS_CACHE_SECONDS:
            return self._districts[1]
        response = await self._request("GET", self._settings.pricing_service_url, DISTRICTS_PATH)
        if response.status == 200 and isinstance(response.body, dict):
            self._districts = (now, response)
        return response

    async def post_quote(self, body: dict[str, Any]) -> UpstreamResponse:
        return await self._request("POST", self._settings.pricing_service_url, QUOTES_PATH, json=body)

    async def get_customer_parcels(self, authorization: str, *, size: int, status: str | None) -> UpstreamResponse:
        # The caller's own Authorization header goes to parcel-service only, whose
        # RBAC decides (SRS 11.1); it is never decoded here.
        params: dict[str, Any] = {"page": 0, "size": size, "sort": "createdAt,desc"}
        if status:
            params["status"] = status
        return await self._request("GET", self._settings.parcel_service_url, CUSTOMER_PARCELS_PATH,
                                   params=params, authorization=authorization)
