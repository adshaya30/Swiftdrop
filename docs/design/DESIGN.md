# SwiftDrop System Architecture & Security Design

## 1. High-Level Architecture

```mermaid
flowchart LR
    Client["Browser / Merchant API Client"] -->|HTTPS 443| Caddy["Caddy TLS Edge"]
    Caddy -->|/api/* /mcp| GW["api-gateway :8080"]
    Caddy -->|/*| FE["frontend (Nginx + React 19)"]

    GW --> Auth["auth-service :8081"]
    GW --> Parcel["parcel-service :8082"]
    GW --> Pricing["pricing-service :8083"]
    GW --> Delivery["delivery-service :8084"]
    GW --> Tracking["tracking-service :8085"]
    GW --> Notif["notification-service :8086"]
    GW --> AI["ai-assistant :8000"]

    Auth --> PG[("PostgreSQL 16 (6 Isolated DBs)")]
    Parcel --> PG
    Pricing --> PG
    Delivery --> PG
    Tracking --> PG
    Notif --> PG

    Auth -->|Outbox| RMQ[["RabbitMQ 4.x (swiftdrop.events)"]]
    Parcel -->|Outbox| RMQ
    Delivery -->|Outbox| RMQ

    RMQ --> Delivery
    RMQ --> Tracking
    RMQ --> Notif
    RMQ --> Parcel

    Notif -->|SMTP| SMTP["SMTP / Mailpit"]
    Notif -->|HMAC-SHA256 HTTPS| Hooks["Merchant Webhooks / mock-merchant"]
```

## 2. Service Responsibilities

| Service | Port | Responsibility | Owned Storage |
|---|---|---|---|
| **api-gateway** | `8080` (mgmt `8090`) | Single ingress proxy, request ID injection, security headers, rate limiting (`/api/v1/auth/**`, assistant/MCP), blocking `/actuator/**` and `/internal/**`, SSE pass-through (`response-timeout: -1`) | Stateless |
| **auth-service** | `8081` | RS256 JWT issuer (holds private key), local auth, account lockout, Google OIDC + PKCE, refresh-token rotation/reuse detection, merchant onboarding & approval/discount/order-approval settings, OAuth2 client credentials | `swiftdrop_auth` |
| **parcel-service** | `8082` | Parcel creation (customer & merchant API), idempotency-key enforcement, lifecycle state transitions, opt-in `PENDING_CONFIRMATION` approval flow, OpenPDF delivery receipts, courier first-name projection | `swiftdrop_parcel` |
| **pricing-service** | `8083` | Sri Lankan districts/zones management, weight-band rate table, size surcharges, server-side fee quotes & breakdowns | `swiftdrop_pricing` |
| **delivery-service** | `8084` | Dispatcher parcel queue, courier roster & workload tracking, assignment/reassignment history, courier daily runs, Proof of Delivery + JPEG resizing | `swiftdrop_delivery` |
| **tracking-service** | `8085` | Immutable parcel timeline projection (`tracking_events`), public tracking view & real-time SSE streams, authenticated timelines, immutable audit log queries | `swiftdrop_tracking` |
| **notification-service** | `8086` | Idempotent EMAIL/SMS notifications, encrypted merchant webhook configuration, HMAC-SHA256 webhook signing, exponential retry scheduler, SSRF validation | `swiftdrop_notification` |
| **ai-assistant** | `8000` | Read-only FastAPI conversational assistant + Streamable HTTP `/mcp` tools backed by public pricing/tracking/parcel APIs | Stateless |
| **frontend** | `8080` (`5173` host) | React 19 + Vite + MUI v7 SPA with role-based portals (Customer, Merchant, Courier, Admin) and public tracking | Static bundle (Nginx) |

## 3. Event & Notification Lifecycle Flow

1. **Creation / Approval:** Customer parcel creation (or merchant order creation when `requiresOrderApproval=false`, or `POST /api/v1/merchant/orders/{id}/approve` when `true`) commits parcel creation + `parcel.created` row in `outbox_events` atomically.
2. **Fan-out:** `delivery-service` (`delivery.events`), `tracking-service` (`tracking.events`), and `notification-service` (`notification.events`) consume `parcel.created`.
3. **Dispatch & Assignment:** Admin assigns/reassigns a courier in `delivery-service`, emitting `delivery.assigned` -> consumed by `tracking-service` and `parcel-service` (`parcel.events`) to update `courierFirstName`.
4. **Status Transitions:** Courier transitions (`PICKED_UP`, `IN_TRANSIT`, `OUT_FOR_DELIVERY`, `DELIVERED`, `FAILED`) commit atomically in `parcel-service`, publishing `parcel.status.changed` to `delivery-service`, `tracking-service` (pushing SSE frames), and `notification-service` (triggering emails/SMS and signed merchant webhooks).

For detailed diagrams see:
- [`docs/design/integration-events.md`](file:///d:/Swiftdrop/docs/design/integration-events.md)
- [`docs/design/create-delivery-sequence.md`](file:///d:/Swiftdrop/docs/design/create-delivery-sequence.md)
- [`docs/design/merchant-order-sequence.md`](file:///d:/Swiftdrop/docs/design/merchant-order-sequence.md)
- [`docs/design/webhook-sequence.md`](file:///d:/Swiftdrop/docs/design/webhook-sequence.md)
- [`docs/design/deployment-diagram.md`](file:///d:/Swiftdrop/docs/design/deployment-diagram.md)

## 4. Security Design

- **Asymmetric JWT (RS256):** Only `auth-service` mounts `swiftdrop_private.pem`; downstream services mount `swiftdrop_public.pem` read-only. Access tokens expire in 15 minutes; refresh tokens live in `HttpOnly`, `SameSite=Strict` cookies (`Secure=true` under HTTPS) with family-based reuse detection.
- **Google OIDC + PKCE:** Authorization code flow with `S256` PKCE, server-stored hashed `OAuthLoginState`, and `HttpOnly` `SameSite=Lax` `sd_oauth` cookie.
- **RBAC & Ownership Isolation:** Spring Security `@PreAuthorize` plus per-query owner scoping (`customerId` / `merchantId` / `courierId`) returning `404 NOT_FOUND` on foreign lookups (`BR-25`). Client-credential (`typ=client`) tokens are accepted only on merchant order endpoints.
- **SSRF & Webhook Security:** `SsrfValidator` rejects cloud metadata (`169.254.169.254`), loopback, and non-HTTPS/private targets unless explicitly allowlisted via `WEBHOOK_ALLOWED_HTTP_HOSTS` (e.g., `mock-merchant` in demo stacks). Payloads are signed with `X-SwiftDrop-Timestamp` + `X-SwiftDrop-Signature` (`sha256=<HMAC>`).
- **Privacy & PII Handling:** Public tracking and customer courier display expose first name only (`courierFirstName`), omitting courier IDs, phones, and emails. Structured logs use `MaskingUtil` and safe `toString()` overrides.

## 5. OpenAPI / API Reference Links

When `SWAGGER_ENABLED=true` locally (direct service ports bound to `127.0.0.1`):
- `auth-service`: `http://127.0.0.1:8081/swagger-ui.html`
- `parcel-service`: `http://127.0.0.1:8082/swagger-ui.html`
- `pricing-service`: `http://127.0.0.1:8083/swagger-ui.html`
- `delivery-service`: `http://127.0.0.1:8084/swagger-ui.html`
- `tracking-service`: `http://127.0.0.1:8085/swagger-ui.html`
- `notification-service`: `http://127.0.0.1:8086/swagger-ui.html`
