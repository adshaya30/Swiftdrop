#!/usr/bin/env bash
set -Eeuo pipefail

ROOT_DIR="${SWIFTDROP_DIR:-/opt/swiftdrop}"
ENV_FILE="$ROOT_DIR/.env"
COMPOSE=(docker compose --project-name swiftdrop-prod --env-file "$ENV_FILE" -f "$ROOT_DIR/compose.yaml" -f "$ROOT_DIR/compose.production.yaml")
HEALTH_TIMEOUT_SECONDS="${HEALTH_TIMEOUT_SECONDS:-240}"

usage() {
  echo "Usage: $0 vX.Y.Z" >&2
  exit 2
}

[[ $# -eq 1 ]] || usage
TARGET_TAG="$1"
[[ "$TARGET_TAG" =~ ^v[0-9]+\.[0-9]+\.[0-9]+([.-][A-Za-z0-9.-]+)?$ ]] || usage
[[ -f "$ROOT_DIR/compose.yaml" && -f "$ROOT_DIR/compose.production.yaml" ]] || {
  echo "Compose files missing in $ROOT_DIR" >&2; exit 1;
}
[[ -f "$ROOT_DIR/.env" ]] || { echo "Production .env missing" >&2; exit 1; }
APP_DOMAIN="$(grep -E '^APP_DOMAIN=' "$ROOT_DIR/.env" | head -n1 | cut -d= -f2- || true)"
[[ -n "$APP_DOMAIN" ]] || { echo "APP_DOMAIN is missing" >&2; exit 1; }
[[ -f "$ROOT_DIR/infrastructure/keys/swiftdrop_private.pem" && -f "$ROOT_DIR/infrastructure/keys/swiftdrop_public.pem" ]] || {
  echo "JWT key pair missing" >&2; exit 1;
}

# Fail closed before changing the release tag if the production template was not completed.
if grep -Eq '=(REPLACE_WITH_|CHANGE_ME_)' "$ENV_FILE"; then
  echo "Production .env still contains a placeholder" >&2; exit 1
fi
for required in APP_DOMAIN PUBLIC_BASE_URL CORS_ALLOWED_ORIGINS IMAGE_NAMESPACE IMAGE_TAG POSTGRES_HOST_PORT \
  POSTGRES_PASSWORD \
  AUTH_DB_PASSWORD PARCEL_DB_PASSWORD PRICING_DB_PASSWORD DELIVERY_DB_PASSWORD TRACKING_DB_PASSWORD \
  NOTIFICATION_DB_PASSWORD RABBITMQ_DEFAULT_USER RABBITMQ_DEFAULT_PASS INTERNAL_API_KEY WEBHOOK_SECRET_ENCRYPTION_KEY \
  BOOTSTRAP_ADMIN_PASSWORD SMTP_HOST SMTP_PORT SMTP_USER SMTP_PASSWORD SMTP_FROM LLM_PROVIDER ANTHROPIC_API_KEY; do
  grep -Eq "^${required}=.+" "$ENV_FILE" || { echo "Missing required setting: $required" >&2; exit 1; }
done
SMTP_HOST_VALUE="$(grep -E '^SMTP_HOST=' "$ENV_FILE" | head -n1 | cut -d= -f2- || true)"
[[ -n "$SMTP_HOST_VALUE" && "$SMTP_HOST_VALUE" != "mailpit" ]] || {
  echo "SMTP_HOST must name a real production SMTP server; Mailpit is development-only" >&2; exit 1;
}
for pair in 'SPRING_PROFILES_ACTIVE=prod' 'SWAGGER_ENABLED=false' 'COOKIE_SECURE=true' \
  'HSTS_ENABLED=true' 'WEBHOOK_ALLOW_PRIVATE_TARGETS=false' 'WEBHOOK_ALLOW_HTTP=false' 'DEMO_SEED_ENABLED=false' \
  'LLM_PROVIDER=anthropic'; do
  grep -Fxq "$pair" "$ENV_FILE" || { echo "Production setting must be $pair" >&2; exit 1; }
done
grep -Fxq "PUBLIC_BASE_URL=https://${APP_DOMAIN}" "$ENV_FILE" || {
  echo "PUBLIC_BASE_URL must equal https://APP_DOMAIN" >&2; exit 1;
}
grep -Fxq "CORS_ALLOWED_ORIGINS=https://${APP_DOMAIN}" "$ENV_FILE" || {
  echo "CORS_ALLOWED_ORIGINS must contain the exact public HTTPS origin" >&2; exit 1;
}

if "${COMPOSE[@]}" config --services | grep -Fxq mailpit; then
  echo "Mailpit must not be present in the production Compose configuration" >&2; exit 1;
fi

PRIVATE_KEY="$ROOT_DIR/infrastructure/keys/swiftdrop_private.pem"
PRIVATE_MODE="$(stat -c '%a' "$PRIVATE_KEY")"
PRIVATE_GID="$(stat -c '%g' "$PRIVATE_KEY")"
[[ "$PRIVATE_MODE" == "640" && "$PRIVATE_GID" == "10001" ]] || {
  echo "Private JWT key must be group 10001, mode 0640 (auth runtime UID/GID 10001)" >&2; exit 1;
}
chmod 600 "$ENV_FILE"

CURRENT_TAG="$(grep -E '^IMAGE_TAG=' "$ENV_FILE" | head -n1 | cut -d= -f2- || true)"
[[ -n "$CURRENT_TAG" ]] || { echo "IMAGE_TAG is missing" >&2; exit 1; }
BACKUP_ENV="$ROOT_DIR/.env.pre-deploy.$(date -u +%Y%m%dT%H%M%SZ)"
cp -p "$ENV_FILE" "$BACKUP_ENV"
chmod 600 "$BACKUP_ENV"

healthcheck_stack() {
  local services=(postgres rabbitmq auth-service parcel-service pricing-service delivery-service tracking-service notification-service ai-assistant frontend api-gateway caddy)
  local deadline=$((SECONDS + HEALTH_TIMEOUT_SECONDS))
  while (( SECONDS < deadline )); do
    local all_ready=1 service container state
    for service in "${services[@]}"; do
      container="$("${COMPOSE[@]}" ps -q "$service" 2>/dev/null || true)"
      [[ -n "$container" ]] || { all_ready=0; break; }
      state="$(docker inspect --format '{{if .State.Health}}{{.State.Health.Status}}{{else}}{{.State.Status}}{{end}}' "$container" 2>/dev/null || true)"
      if [[ "$state" != "healthy" && "$state" != "running" ]]; then all_ready=0; break; fi
    done
    if (( all_ready )); then
      if curl --fail --silent --show-error --max-time 10 "https://${APP_DOMAIN}/healthz" >/dev/null \
        && curl --fail --silent --show-error --max-time 10 "https://${APP_DOMAIN}/api/v1/public/districts" >/dev/null; then
        return 0
      fi
    fi
    sleep 5
  done
  return 1
}

rollback() {
  local failed_tag="$TARGET_TAG"
  echo "Release $failed_tag failed health checks; restoring prior tag $CURRENT_TAG" >&2
  cp -p "$BACKUP_ENV" "$ENV_FILE"
  "${COMPOSE[@]}" pull || true
  "${COMPOSE[@]}" up -d --no-build || true
  if healthcheck_stack; then
    echo "Rollback to $CURRENT_TAG is healthy. Data volumes were retained."
  else
    echo "Rollback was started but did not pass health checks; inspect Compose logs." >&2
  fi
}

on_error() {
  local status=$?
  trap - ERR
  if [[ -n "${CURRENT_TAG:-}" && "$TARGET_TAG" != "$CURRENT_TAG" ]]; then rollback; fi
  exit "$status"
}
trap on_error ERR

TEMP_ENV="$(mktemp "$ROOT_DIR/.env.release.XXXXXX")"
awk -v tag="$TARGET_TAG" 'BEGIN { found=0 } /^IMAGE_TAG=/ { print "IMAGE_TAG=" tag; found=1; next } { print } END { if (!found) print "IMAGE_TAG=" tag }' "$ENV_FILE" > "$TEMP_ENV"
chmod 600 "$TEMP_ENV"
mv "$TEMP_ENV" "$ENV_FILE"

"${COMPOSE[@]}" pull
"${COMPOSE[@]}" up -d --no-build
if ! healthcheck_stack; then
  rollback
  trap - ERR
  exit 1
fi

echo "Release $TARGET_TAG passed container health checks, HTTPS frontend check, and public API check."
echo "Previous environment backup: $BACKUP_ENV"
