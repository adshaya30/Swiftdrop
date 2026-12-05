# Azure VM Deployment & Operations Guide

This guide covers configuring and operating SwiftDrop behind Caddy HTTPS (`compose.yaml` + `compose.production.yaml`) at `https://<your-domain>` (for example `https://swiftdrop-demo.indiasouthcentral.cloudapp.azure.com`).

---

## 1. Required `.env` Environment Variable Keys (Names Only)

Never commit `.env` or any secret values. Ensure these keys are configured in the VM `.env` (`chmod 600`):

- **Images & Edge Host:** `IMAGE_NAMESPACE`, `IMAGE_TAG`, `APP_DOMAIN`, `PUBLIC_BASE_URL`, `CORS_ALLOWED_ORIGINS`
- **HTTP / Cookie Security:** `SPRING_PROFILES_ACTIVE`, `SWAGGER_ENABLED`, `LOG_LEVEL`, `HSTS_ENABLED`, `COOKIE_SECURE`, `RATE_LIMIT_ENABLED`
- **Database Credentials:** `POSTGRES_USER`, `POSTGRES_PASSWORD`, `POSTGRES_DB`, `POSTGRES_HOST_PORT`, `AUTH_DB_PASSWORD`, `PARCEL_DB_PASSWORD`, `PRICING_DB_PASSWORD`, `DELIVERY_DB_PASSWORD`, `TRACKING_DB_PASSWORD`, `NOTIFICATION_DB_PASSWORD`
- **RabbitMQ & Inter-Service Auth:** `RABBITMQ_DEFAULT_USER`, `RABBITMQ_DEFAULT_PASS`, `INTERNAL_API_KEY`, `JWT_PRIVATE_KEY_PATH`, `JWT_PUBLIC_KEY_PATH`, `JWT_ACCESS_TTL_MINUTES`, `REFRESH_TTL_DAYS`, `REFRESH_ABSOLUTE_TTL_DAYS`, `REFRESH_GRACE_SECONDS`
- **Admin Bootstrap & Optional Demo Seed:** `BOOTSTRAP_ADMIN_EMAIL`, `BOOTSTRAP_ADMIN_NAME`, `BOOTSTRAP_ADMIN_PASSWORD`, `DEMO_SEED_ENABLED`, `DEMO_USER_PASSWORD`
- **Google OIDC (Optional):** `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET`, `GOOGLE_REDIRECT_URI`
- **Notifications & Webhooks:** `SMTP_HOST`, `SMTP_PORT`, `SMTP_USER`, `SMTP_PASSWORD`, `SMTP_FROM`, `SMS_PROVIDER`, `WEBHOOK_SECRET_ENCRYPTION_KEY`, `WEBHOOK_ALLOW_PRIVATE_TARGETS`, `WEBHOOK_ALLOW_HTTP`, `WEBHOOK_ALLOWED_HTTP_HOSTS`, `WEBHOOK_TIMEOUT_SECONDS`, `WEBHOOK_MAX_ATTEMPTS`, `WEBHOOK_RETRY_DELAYS`
- **AI Assistant (Optional):** `LLM_PROVIDER`, `LLM_MODEL`, `ANTHROPIC_API_KEY`
- **Pricing / Delivery Limits:** `MAX_PARCEL_WEIGHT_KG`, `MAX_UPLOAD_MB`, `MAX_STORED_PHOTO_MB`, `OUTBOX_POLL_INTERVAL_MS`

### HTTPS Settings Checklist
Set the following for HTTPS production hosting:
- `APP_DOMAIN=<your-host>` (e.g. `swiftdrop-demo.indiasouthcentral.cloudapp.azure.com`)
- `PUBLIC_BASE_URL=https://<your-host>` (no trailing slash)
- `CORS_ALLOWED_ORIGINS=https://<your-host>`
- `COOKIE_SECURE=true`
- `HSTS_ENABLED=true`
- `WEBHOOK_ALLOW_PRIVATE_TARGETS=false`
- `WEBHOOK_ALLOW_HTTP=false`
- `WEBHOOK_ALLOWED_HTTP_HOSTS=mock-merchant` (allows `http://mock-merchant:9000/webhook` only when running with `--profile demo`; leave empty if `mock-merchant` is not enabled)

### Google Cloud Console Configuration
Under **APIs & Services -> Credentials -> OAuth 2.0 Client IDs**, add the exact **Authorized redirect URI**:
```text
https://<your-host>/api/v1/auth/google/callback
```
For example:
```text
https://swiftdrop-demo.indiasouthcentral.cloudapp.azure.com/api/v1/auth/google/callback
```
Match `GOOGLE_REDIRECT_URI=${PUBLIC_BASE_URL}/api/v1/auth/google/callback` in `.env`.

---

## 2. Docker Compose Commands

### Full Stack Startup (HTTPS Edge + Services)
```bash
docker compose -f compose.yaml -f compose.production.yaml up -d --build
```
Include `mock-merchant` only when running demo webhook testing:
```bash
docker compose -f compose.yaml -f compose.production.yaml --profile demo up -d --build
```

### Rebuild Only Frontend and API Gateway After UI/Gateway Changes
```bash
docker compose -f compose.yaml -f compose.production.yaml build --no-cache frontend api-gateway
docker compose -f compose.yaml -f compose.production.yaml up -d --no-deps frontend api-gateway
```

### Rebuild a Specific Backend Service (e.g. `parcel-service`, `auth-service`)
```bash
docker compose -f compose.yaml -f compose.production.yaml build auth-service parcel-service
docker compose -f compose.yaml -f compose.production.yaml up -d --no-deps auth-service parcel-service
```

---

## 3. Container Health Verification

```bash
# 1. Check all container statuses and healthchecks
docker compose -f compose.yaml -f compose.production.yaml ps

# 2. Tail logs for a specific service if unhealthy
docker compose -f compose.yaml -f compose.production.yaml logs --tail=100 api-gateway auth-service parcel-service

# 3. Verify external HTTPS ingress & internal-path isolation
curl -sS -o /dev/null -w "%{http_code}\n" https://<your-host>/
curl -sS -o /dev/null -w "%{http_code}\n" https://<your-host>/api/v1/public/districts
curl -sS -o /dev/null -w "%{http_code}\n" https://<your-host>/actuator/health   # Must return 404
curl -sS -o /dev/null -w "%{http_code}\n" https://<your-host>/internal/v1/users # Must return 404
```

---

## 4. SSH Tunnel Access for `127.0.0.1`-Bound Tools

Database, RabbitMQ, Mailpit, and Mock Merchant ports bind strictly to `127.0.0.1` on the VM (never exposed publicly). Forward them over SSH from your local machine:

```bash
ssh -N \
  -L 8025:127.0.0.1:8025 \
  -L 15672:127.0.0.1:15672 \
  -L 9090:127.0.0.1:9090 \
  <vm-user>@<your-host>
```

Once connected locally:
- **Mailpit UI (local/dev SMTP):** `http://localhost:8025`
- **RabbitMQ Management UI:** `http://localhost:15672`
- **Mock Merchant UI:** `http://localhost:9090` (webhook receiver URL configured inside SwiftDrop is internal Docker URL `http://mock-merchant:9000/webhook`)
