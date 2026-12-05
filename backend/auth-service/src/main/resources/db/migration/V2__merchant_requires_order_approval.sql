-- Phase 5: opt-in per-merchant setting so orders may start in PENDING_CONFIRMATION.
ALTER TABLE merchants
    ADD COLUMN requires_order_approval BOOLEAN NOT NULL DEFAULT FALSE;
