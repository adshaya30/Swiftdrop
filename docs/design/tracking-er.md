# Tracking Service ER Diagram (`docs/design/tracking-er.md`)

Database: `swiftdrop_tracking` (`backend/tracking-service/src/main/resources/db/migration/V1__init.sql`)

```mermaid
erDiagram
    TRACKING_PARCELS ||--o{ TRACKING_EVENTS : "has timeline events"

    TRACKING_PARCELS {
        uuid parcel_id PK
        varchar tracking_number UK
        varchar status
        int status_sequence
        varchar owner_type
        uuid customer_id
        uuid merchant_id
        varchar origin_district_name
        varchar origin_zone_name
        varchar destination_district_name
        varchar destination_zone_name
        uuid courier_id
        varchar courier_first_name
        timestamptz created_at
        timestamptz updated_at
    }

    TRACKING_EVENTS {
        bigserial id PK
        uuid parcel_id FK
        int sequence
        varchar from_status
        varchar to_status
        uuid actor_user_id
        varchar actor_role
        varchar failure_reason_code
        varchar note
        timestamptz occurred_at
        timestamptz created_at
    }

    AUDIT_LOGS {
        bigserial id PK
        uuid event_id UK
        varchar service
        uuid actor_user_id
        varchar actor_role
        varchar action
        varchar entity_type
        varchar entity_id
        jsonb details
        timestamptz occurred_at
        timestamptz created_at
    }

    PROCESSED_EVENTS {
        uuid event_id PK
        timestamptz processed_at
    }
```

## Notes
- `tracking_events` is append-only and protected by PostgreSQL trigger `trg_tracking_events_immutable` rejecting `UPDATE` and `DELETE`.
- `courier_first_name` stores first name only so customer/merchant timeline views can display the courier's first name without exposing `courier_id`, phone, or email.
