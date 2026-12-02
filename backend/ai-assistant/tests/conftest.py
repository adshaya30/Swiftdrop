from __future__ import annotations

import pytest

from app.config import Settings

TRACKING = "http://tracking.test"
PRICING = "http://pricing.test"
PARCEL = "http://parcel.test"
PUBLIC = "http://localhost:8080"


def make_settings(**overrides: object) -> Settings:
    values: dict[str, object] = {
        "llm_provider": "mock",
        "tracking_service_url": TRACKING,
        "pricing_service_url": PRICING,
        "parcel_service_url": PARCEL,
        "public_base_url": PUBLIC,
    }
    values.update(overrides)
    return Settings(**values)  # type: ignore[arg-type]


@pytest.fixture
def settings() -> Settings:
    return make_settings()

