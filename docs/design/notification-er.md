# Notification Service ER Diagram (`docs/design/notification-er.md`)

Database: `swiftdrop_notification` (`backend/notification-service/src/main/resources/db/migration/V1__init.sql`)

```mermaid
erDiagram
    MERCHANT_WEBHOOK_CONFIG ||--o{ WEBHOOK_DELIVERIES : "configures target"

    NOTIFICATIONS {
        uuid id PK
        uuid event_id
        varchar event_type
        varchar tracking_number
        varchar channel
        varchar recipient_kind
        varchar status
        varchar template_code
        varchar destination_masked
        varchar body_preview
        int attempts
        varchar error_summary
        timestamptz created_at
        timestamptz sent_at
    }

    MERCHANT_WEBHOOK_CONFIG {
        uuid merchant_id PK
        varchar url
        bytea secret_encrypted
        boolean enabled
        timestamptz created_at
        timestamptz updated_at
    }

    WEBHOOK_DELIVERIES {
        uuid id PK
        uuid event_id UK
        uuid merchant_id FK
        varchar event_type
        varchar tracking_number
        jsonb payload
        varchar target_url
        varchar status
        int attempt_count
        timestamptz next_attempt_at
        int last_http_status
        varchar last_error
        timestamptz created_at
        timestamptz last_attempt_at
        timestamptz completed_at
    }
```

## Notes
- `notifications` enforces unique `(event_id, channel, recipient_kind)` and uses `NotificationLockService` so duplicate RabbitMQ deliveries never emit duplicate emails or SMS.
- `merchant_webhook_config.secret_encrypted` stores AES-GCM encrypted signing secrets using `WEBHOOK_SECRET_ENCRYPTION_KEY`.
- `webhook_deliveries` enforces unique `event_id` for idempotent webhook queuing across retries.
