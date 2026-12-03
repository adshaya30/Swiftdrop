"""Upstream payloads shaped like the real DTOs (tracking, pricing, parcel services)."""

from __future__ import annotations

import copy
from typing import Any

TRACKING_NUMBER = "SD-7K2M9QX4TB"

TRACKING_VIEW: dict[str, Any] = {
    "trackingNumber": TRACKING_NUMBER,
    "status": "IN_TRANSIT",
    "createdAt": "2026-11-04T00:00:00Z",
    "updatedAt": "2026-11-04T06:15:00Z",
    "origin": {"districtName": "Colombo", "zoneName": "Western"},
    "destination": {"districtName": "Kandy", "zoneName": "Central"},
    "history": [
        {"status": "CREATED", "at": "2026-11-04T00:00:00Z", "failureReasonLabel": None},
        {"status": "PICKED_UP", "at": "2026-11-04T03:00:00Z", "failureReasonLabel": None},
        {"status": "IN_TRANSIT", "at": "2026-11-04T06:15:00Z", "failureReasonLabel": None},
    ],
}

# maxWeightKg deliberately NOT 30: proves the limit is read from the endpoint (FR-AI-004).
DISTRICTS: dict[str, Any] = {
    "maxWeightKg": 25.00,
    "sizes": [
        {"size": "SMALL", "surcharge": 0.00, "description": "30 x 20 x 10 cm"},
        {"size": "MEDIUM", "surcharge": 150.00, "description": "50 x 40 x 30 cm"},
        {"size": "LARGE", "surcharge": 400.00, "description": "80 x 60 x 50 cm"},
    ],
    "districts": [
        {"code": "COLOMBO", "name": "Colombo", "zoneCode": "WESTERN", "zoneName": "Western"},
        {"code": "GAMPAHA", "name": "Gampaha", "zoneCode": "WESTERN", "zoneName": "Western"},
        {"code": "KANDY", "name": "Kandy", "zoneCode": "CENTRAL", "zoneName": "Central"},
        {"code": "NUWARA_ELIYA", "name": "Nuwara Eliya", "zoneCode": "CENTRAL", "zoneName": "Central"},
        {"code": "JAFFNA", "name": "Jaffna", "zoneCode": "NORTH_EAST", "zoneName": "Northern & Eastern"},
    ],
}

QUOTE_COLOMBO_KANDY_SMALL: dict[str, Any] = {
    "currency": "LKR",
    "originZone": {"code": "WESTERN", "name": "Western"},
    "destinationZone": {"code": "CENTRAL", "name": "Central"},
    "baseFee": 500.00,
    "weightFee": 150.00,
    "sizeSurcharge": 0.00,
    "discountAmount": 0.00,
    "total": 650.00,
}

# Personal data that must never reach the model (FR-AI-006).
PII_VALUES = [
    "Nimal Perera", "+94771234567", "12 Temple Road", "Apartment 4", "Dehiwala", "10350",
    "Saman Silva", "+94719876543", "45 Hill Street", "Peradeniya", "20000", "saman@example.com",
    "Leave at the side gate", "Birthday gift: watch",
]


def parcel_item(tracking: str = TRACKING_NUMBER, status: str = "CREATED") -> dict[str, Any]:
    return {
        "id": "5b2f8a0e-1c7a-4a52-9d0e-0b6a3c1f9e11",
        "trackingNumber": tracking,
        "status": status,
        "ownerType": "CUSTOMER",
        "merchantReference": None,
        "pickup": {"contactName": "Nimal Perera", "contactPhone": "+94771234567",
                   "addressLine1": "12 Temple Road", "addressLine2": "Apartment 4", "city": "Dehiwala",
                   "districtCode": "COLOMBO", "districtName": "Colombo", "postalCode": "10350"},
        "dropoff": {"contactName": "Saman Silva", "contactPhone": "+94719876543",
                    "addressLine1": "45 Hill Street", "addressLine2": None, "city": "Peradeniya",
                    "districtCode": "KANDY", "districtName": "Kandy", "postalCode": "20000",
                    "contactEmail": "saman@example.com"},
        "parcel": {"weightKg": 2.0, "size": "SMALL", "description": "Birthday gift: watch"},
        "deliveryInstructions": "Leave at the side gate",
        "originZone": {"code": "WESTERN", "name": "Western"},
        "destinationZone": {"code": "CENTRAL", "name": "Central"},
        "fee": {"currency": "LKR", "baseFee": 500.0, "weightFee": 150.0, "sizeSurcharge": 0.0,
                "discountAmount": 0.0, "total": 650.0},
        "createdAt": "2026-11-04T00:00:00Z",
        "updatedAt": "2026-11-04T00:00:00Z",
    }


def parcels_page(items: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    items = [parcel_item()] if items is None else items
    return {"items": items, "page": 0, "size": 5, "totalItems": len(items), "totalPages": 1}


def clone(value: dict[str, Any]) -> dict[str, Any]:
    return copy.deepcopy(value)
