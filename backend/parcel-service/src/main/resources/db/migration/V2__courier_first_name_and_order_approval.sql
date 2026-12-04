-- Bug B: persist courier_first_name on parcel-service read model (updated via parcel.events).
-- Phase 5: support PENDING_CONFIRMATION status for opt-in merchant order approval.
ALTER TABLE parcels DROP CONSTRAINT parcels_status_check;
ALTER TABLE parcels ADD CONSTRAINT parcels_status_check
    CHECK (status IN ('PENDING_CONFIRMATION','CREATED','PICKED_UP','IN_TRANSIT','OUT_FOR_DELIVERY','DELIVERED','FAILED','CANCELLED'));

ALTER TABLE parcels ADD COLUMN courier_first_name VARCHAR(80);

CREATE TABLE IF NOT EXISTS processed_events (
    event_id UUID PRIMARY KEY,
    processed_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
