#!/usr/bin/env bash
set -Eeuo pipefail
umask 077

ROOT_DIR=/opt/swiftdrop
PROJECT=swiftdrop-evaluation
SITE_DOMAIN=swiftdrop-demo.indiasouthcentral.cloudapp.azure.com
FRONTEND_HEALTH_URL=http://127.0.0.1:18080/healthz
PUBLIC_HEALTH_URL="https://${SITE_DOMAIN}/healthz"
PUBLIC_API_HEALTH_URL="https://${SITE_DOMAIN}/api/v1/public/districts"
ENV_FILE="$ROOT_DIR/.env"
IMAGE_TAG_FILE="$ROOT_DIR/.env.evaluation-images"
BACKUP_DIR="$ROOT_DIR/.evaluation-deployment-backups"
SERVICES=(api-gateway auth-service parcel-service pricing-service delivery-service tracking-service notification-service ai-assistant frontend)
INFRA_SERVICES=(postgres rabbitmq mailpit auth-service parcel-service pricing-service delivery-service tracking-service notification-service ai-assistant frontend api-gateway)
JAVA_SERVICES=(api-gateway auth-service parcel-service pricing-service delivery-service tracking-service notification-service)

usage() {
  echo "Usage: $0 <40-character-commit-sha> <comma-separated-services-or--> <staged-compose.yaml> <staged-compose.evaluation.yaml>" >&2
  exit 2
}

die() {
  echo "Evaluation deployment: $*" >&2
  if [[ "${deployment_started:-0}" == 1 ]]; then
    rollback || true
  elif [[ "${compose_files_changed:-0}" == 1 ]]; then
    restore_compose_files "$old_compose_backup" "$old_eval_backup" || true
  fi
  exit 1
}

[[ $# -eq 4 ]] || usage
RELEASE_SHA="$1"
SERVICE_CSV="$2"
STAGED_COMPOSE="$3"
STAGED_EVALUATION_COMPOSE="$4"
GHCR_NAMESPACE="${GHCR_IMAGE_NAMESPACE:-}"

[[ "$RELEASE_SHA" =~ ^[0-9a-f]{40}$ ]] || usage
[[ "$GHCR_NAMESPACE" =~ ^ghcr\.io/[a-z0-9._-]+/[a-z0-9._-]+$ ]] || die "GHCR image namespace is missing or invalid."
[[ "$SERVICE_CSV" == "-" || "$SERVICE_CSV" =~ ^[a-z,-]+$ ]] || usage
[[ -f "$ROOT_DIR/compose.yaml" && -f "$ROOT_DIR/compose.evaluation.yaml" ]] || die "Current Compose files are missing from $ROOT_DIR."
[[ -f "$ENV_FILE" ]] || die "The VM .env file is missing; no changes were made."
[[ -f "$ROOT_DIR/infrastructure/keys/swiftdrop_private.pem" && -f "$ROOT_DIR/infrastructure/keys/swiftdrop_public.pem" ]] || die "The VM JWT key pair is missing; no changes were made."
[[ -f "$STAGED_COMPOSE" && -f "$STAGED_EVALUATION_COMPOSE" ]] || die "Staged Compose files are missing."
[[ "$(basename "$STAGED_COMPOSE")" == compose.yaml && "$(basename "$STAGED_EVALUATION_COMPOSE")" == compose.evaluation.yaml ]] || die "Unexpected staged Compose filenames."

declare -A allowed=()
for service in "${SERVICES[@]}"; do allowed["$service"]=1; done
UPDATED_SERVICES=()
if [[ "$SERVICE_CSV" != "-" ]]; then
  IFS=, read -r -a UPDATED_SERVICES <<< "$SERVICE_CSV"
  ((${#UPDATED_SERVICES[@]} > 0)) || usage
  declare -A seen=()
  for service in "${UPDATED_SERVICES[@]}"; do
    [[ -n "${allowed[$service]:-}" ]] || die "Unrecognized application service: $service"
    [[ -z "${seen[$service]:-}" ]] || die "Duplicate application service: $service"
    seen["$service"]=1
  done
fi

if [[ ! -f "$IMAGE_TAG_FILE" ]]; then
  [[ ${#UPDATED_SERVICES[@]} -eq ${#SERVICES[@]} ]] || die "Initial GHCR activation requires all nine images before switching the running stack."
fi

command -v docker >/dev/null || die "Docker is unavailable."
command -v curl >/dev/null || die "curl is unavailable."
command -v python3 >/dev/null || die "python3 is unavailable."
docker compose version >/dev/null 2>&1 || die "Docker Compose is unavailable."

mkdir -p "$BACKUP_DIR"
chmod 700 "$BACKUP_DIR"
mkdir -p "$ROOT_DIR/backups/evaluation"
chmod 700 "$ROOT_DIR/backups/evaluation"

compose() {
  local args=(docker compose --project-name "$PROJECT" --env-file "$ENV_FILE")
  [[ -f "$IMAGE_TAG_FILE" ]] && args+=(--env-file "$IMAGE_TAG_FILE")
  args+=(-f "$ROOT_DIR/compose.yaml" -f "$ROOT_DIR/compose.evaluation.yaml")
  "${args[@]}" "$@"
}

check_public_ports() {
  compose config --format json | python3 -c '
import json, sys
config = json.load(sys.stdin)
frontend_upstream = False
for name, service in config.get("services", {}).items():
    for port in service.get("ports") or []:
        host = str(port.get("host_ip") or "")
        published = str(port.get("published") or "")
        target = str(port.get("target") or "")
        if host not in ("127.0.0.1", "::1"):
            raise SystemExit("Application service " + name + " is not loopback-bound")
        if name == "frontend" and host == "127.0.0.1" and published == "18080" and target == "8080":
            frontend_upstream = True
if not frontend_upstream:
    raise SystemExit("Expected frontend binding 127.0.0.1:18080->8080 for the VM Caddy service")
'
}

capture_failure_diagnostics() {
  local reason="$1"
  local diagnostic_dir="$BACKUP_DIR/diagnostics-${RELEASE_SHA}-$(date -u +%Y%m%dT%H%M%SZ)"
  local service container status
  install -d -m 0700 "$diagnostic_dir"
  printf '%s\n' "$reason" > "$diagnostic_dir/summary.txt"
  chmod 600 "$diagnostic_dir/summary.txt"
  echo "Deployment health did not pass: $reason" >&2
  for service in "${INFRA_SERVICES[@]}"; do
    container="$(compose ps -q "$service" 2>/dev/null || true)"
    if [[ -z "$container" ]]; then
      status=missing
    else
      status="$(docker inspect --format '{{if .State.Health}}{{.State.Health.Status}}{{else}}{{.State.Status}}{{end}}' "$container" 2>/dev/null || echo unknown)"
      docker logs --tail 100 "$container" > "$diagnostic_dir/${service}.log" 2>&1 || true
      chmod 600 "$diagnostic_dir/${service}.log" 2>/dev/null || true
    fi
    printf '%s: %s\n' "$service" "$status" | tee -a "$diagnostic_dir/summary.txt" >&2
  done
  systemctl status caddy --no-pager > "$diagnostic_dir/caddy-status.log" 2>&1 || true
  journalctl -u caddy -n 100 --no-pager > "$diagnostic_dir/caddy-journal.log" 2>&1 || true
  chmod 600 "$diagnostic_dir/caddy-status.log" "$diagnostic_dir/caddy-journal.log" 2>/dev/null || true
  echo "Private diagnostics saved on the VM at $diagnostic_dir (not copied to Actions logs)." >&2
}

check_stack_health() {
  local timeout_seconds="$1"
  local deadline=$((SECONDS + timeout_seconds))
  local service container status state all_ready
  local -a pending=()
  while (( SECONDS < deadline )); do
    all_ready=1
    pending=()
    for service in "${INFRA_SERVICES[@]}"; do
      container="$(compose ps -q "$service" 2>/dev/null || true)"
      if [[ -z "$container" ]]; then
        all_ready=0
        pending+=("$service=missing")
        continue
      fi
      status="$(docker inspect --format '{{if .State.Health}}{{.State.Health.Status}}{{else}}no-healthcheck{{end}}' "$container" 2>/dev/null || echo unknown)"
      state="$(docker inspect --format '{{.State.Status}}' "$container" 2>/dev/null || echo unknown)"
      if [[ "$status" != healthy && ! ( "$status" == no-healthcheck && "$state" == running ) ]]; then
        all_ready=0
        pending+=("$service=$status/$state")
      fi
    done
    if (( all_ready )) \
      && systemctl is-active --quiet caddy \
      && curl --fail --silent --max-time 10 "$FRONTEND_HEALTH_URL" >/dev/null 2>&1 \
      && curl --fail --silent --max-time 15 --resolve "${SITE_DOMAIN}:443:127.0.0.1" "$PUBLIC_API_HEALTH_URL" >/dev/null 2>&1 \
      && curl --fail --silent --max-time 15 --resolve "${SITE_DOMAIN}:443:127.0.0.1" "$PUBLIC_HEALTH_URL" >/dev/null 2>&1; then
      return 0
    fi
    sleep 5
  done
  printf -v pending_text '%s, ' "${pending[@]:-health endpoints or Caddy}"
  capture_failure_diagnostics "Timed out after ${timeout_seconds}s; latest pending services: ${pending_text%, }. Check Caddy HTTPS and API routing."
  return 1
}

restore_compose_files() {
  local backup_compose="$1" backup_evaluation="$2"
  [[ -f "$backup_compose" ]] && install -o root -g root -m 0644 "$backup_compose" "$ROOT_DIR/compose.yaml"
  [[ -f "$backup_evaluation" ]] && install -o root -g root -m 0644 "$backup_evaluation" "$ROOT_DIR/compose.evaluation.yaml"
}

image_tag_key() {
  case "$1" in
    api-gateway) echo IMAGE_TAG_API_GATEWAY ;;
    auth-service) echo IMAGE_TAG_AUTH_SERVICE ;;
    parcel-service) echo IMAGE_TAG_PARCEL_SERVICE ;;
    pricing-service) echo IMAGE_TAG_PRICING_SERVICE ;;
    delivery-service) echo IMAGE_TAG_DELIVERY_SERVICE ;;
    tracking-service) echo IMAGE_TAG_TRACKING_SERVICE ;;
    notification-service) echo IMAGE_TAG_NOTIFICATION_SERVICE ;;
    ai-assistant) echo IMAGE_TAG_AI_ASSISTANT ;;
    frontend) echo IMAGE_TAG_FRONTEND ;;
    *) return 1 ;;
  esac
}

backup_id="${RELEASE_SHA}-$(date -u +%Y%m%dT%H%M%SZ)"
old_compose_backup="$BACKUP_DIR/compose-before-${backup_id}.yaml"
old_eval_backup="$BACKUP_DIR/compose-evaluation-before-${backup_id}.yaml"
old_tags_backup="$BACKUP_DIR/image-tags-before-${backup_id}.env"
image_ids_backup="$BACKUP_DIR/image-ids-before-${backup_id}.txt"
tag_state_existed=0
compose_files_changed=0
state_changed=0
deployment_started=0

record_previous_images() {
  local service container image_id namespace tag key
  namespace="$(sed -n 's/^IMAGE_NAMESPACE=//p' "$ENV_FILE" | head -n 1)"
  namespace="${namespace:-swiftdrop}"
  tag="$(sed -n 's/^IMAGE_TAG=//p' "$ENV_FILE" | head -n 1)"
  tag="${tag:-1.0.0}"
  if [[ -f "$IMAGE_TAG_FILE" ]]; then
    namespace="$(sed -n 's/^IMAGE_NAMESPACE=//p' "$IMAGE_TAG_FILE" | head -n 1)"
    namespace="${namespace:-$GHCR_NAMESPACE}"
  fi
  : > "$image_ids_backup"
  chmod 600 "$image_ids_backup"
  for service in "${SERVICES[@]}"; do
    container="$(compose ps -q "$service" 2>/dev/null || true)"
    [[ -n "$container" ]] || die "Cannot record prior image for $service."
    image_id="$(docker inspect --format '{{.Image}}' "$container")"
    if [[ -f "$IMAGE_TAG_FILE" ]]; then
      key="$(image_tag_key "$service")"
      tag="$(sed -n "s/^${key}=//p" "$IMAGE_TAG_FILE" | head -n 1)"
      [[ -n "$tag" ]] || die "Prior immutable image tag is missing for $service."
    fi
    printf '%s\t%s\t%s/%s:%s\n' "$service" "$image_id" "$namespace" "$service" "$tag" >> "$image_ids_backup"
  done
}

restore_previous_images() {
  local service image_id image_ref
  [[ -f "$image_ids_backup" ]] || return 0
  while IFS=$'\t' read -r service image_id image_ref; do
    [[ -n "$image_id" && -n "$image_ref" ]] || continue
    if docker image inspect "$image_id" >/dev/null 2>&1; then
      docker image tag "$image_id" "$image_ref"
    fi
  done < "$image_ids_backup"
}

rollback() {
  local status=0
  echo "Deployment health check failed; restoring the prior application image references and Compose files." >&2
  if (( tag_state_existed )); then
    install -o root -g root -m 0600 "$old_tags_backup" "$IMAGE_TAG_FILE" || status=1
  else
    rm -f -- "$IMAGE_TAG_FILE" || status=1
  fi
  restore_compose_files "$old_compose_backup" "$old_eval_backup" || status=1
  restore_previous_images || status=1
  if ! compose up -d --no-build; then status=1; fi
  if (( status == 0 )) && check_stack_health 300; then
    echo "Application rollback passed container and HTTP health checks. PostgreSQL backup retained; database was not restored."
  else
    echo "Application rollback needs operator attention; inspect Compose status and logs. Data volumes were not removed." >&2
    status=1
  fi
  return "$status"
}

on_error() {
  local status=$?
  trap - ERR
  if (( deployment_started )); then
    rollback || true
  elif (( compose_files_changed )); then
    restore_compose_files "$old_compose_backup" "$old_eval_backup" || true
  fi
  exit "$status"
}
trap on_error ERR

# Refuse to attach to a different Compose project or silently create empty databases.
for volume in "${PROJECT}_pgdata" "${PROJECT}_rabbitmqdata"; do
  docker volume inspect "$volume" >/dev/null 2>&1 || die "Expected persistent volume $volume is missing; refusing to create a fresh database."
done

echo "Checking the current evaluation stack before deployment."
check_stack_health 180 || die "The current 12-container stack is not healthy; refusing to update it."
check_public_ports || die "Compose must keep every application port private and bind frontend only to 127.0.0.1:18080."

free_kb="$(df -Pk "$ROOT_DIR" | awk 'NR == 2 {print $4}')"
[[ "$free_kb" =~ ^[0-9]+$ ]] || die "Could not determine available disk space."
(( free_kb >= 5242880 )) || die "Less than 5 GiB disk space is free; refusing deployment."
echo "Available disk before image pulls: $((free_kb / 1024)) MiB."

cp -p "$ROOT_DIR/compose.yaml" "$old_compose_backup"
cp -p "$ROOT_DIR/compose.evaluation.yaml" "$old_eval_backup"
chmod 600 "$old_compose_backup" "$old_eval_backup"
if [[ -f "$IMAGE_TAG_FILE" ]]; then
  cp -p "$IMAGE_TAG_FILE" "$old_tags_backup"
  chmod 600 "$old_tags_backup"
  tag_state_existed=1
fi
install -o root -g root -m 0644 "$STAGED_COMPOSE" "$ROOT_DIR/compose.yaml"
compose_files_changed=1
install -o root -g root -m 0644 "$STAGED_EVALUATION_COMPOSE" "$ROOT_DIR/compose.evaluation.yaml"
compose config --quiet
check_public_ports || die "Updated Compose configuration would expose an internal service port publicly."

# Pull immutable SHA-tagged application images one at a time. Containers are untouched until every pull succeeds.
for service in "${UPDATED_SERVICES[@]}"; do
  tag_key="$(image_tag_key "$service")"
  echo "Pulling $service image for commit $RELEASE_SHA."
  compose_env=(IMAGE_NAMESPACE="$GHCR_NAMESPACE" "$tag_key=$RELEASE_SHA")
  compose_args=(docker compose --project-name "$PROJECT" --env-file "$ENV_FILE")
  [[ -f "$IMAGE_TAG_FILE" ]] && compose_args+=(--env-file "$IMAGE_TAG_FILE")
  compose_args+=(-f "$ROOT_DIR/compose.yaml" -f "$ROOT_DIR/compose.evaluation.yaml")
  env "${compose_env[@]}" "${compose_args[@]}" pull "$service"
done

# Back up all application databases before starting any Java service that may run Flyway migrations.
needs_database_backup=0
for service in "${UPDATED_SERVICES[@]}"; do
  for java_service in "${JAVA_SERVICES[@]}"; do
    if [[ "$service" == "$java_service" ]]; then needs_database_backup=1; fi
  done
done
if (( needs_database_backup )); then
  free_kb="$(df -Pk "$ROOT_DIR" | awk 'NR == 2 {print $4}')"
  postgres_container="$(compose ps -q postgres)"
  database_bytes="$(docker exec "$postgres_container" sh -c 'PGPASSWORD="$POSTGRES_PASSWORD" psql -U "$POSTGRES_USER" -d postgres -Atc "SELECT COALESCE(SUM(pg_database_size(datname)),0) FROM pg_database WHERE NOT datistemplate"')"
  [[ "$database_bytes" =~ ^[0-9]+$ ]] || die "Could not estimate database backup size."
  required_kb=$((database_bytes / 1024 + 1048576))
  (( required_kb >= 2097152 )) || required_kb=2097152
  (( free_kb >= required_kb )) || die "Insufficient disk space for a protected PostgreSQL backup; refusing deployment."
  backup_file="$ROOT_DIR/backups/evaluation/postgres-before-${RELEASE_SHA}-$(date -u +%Y%m%dT%H%M%SZ).sql.gz"
  backup_temp="${backup_file}.tmp"
  echo "Creating protected PostgreSQL backup before Java service update."
  if ! docker exec "$postgres_container" sh -c 'PGPASSWORD="$POSTGRES_PASSWORD" pg_dumpall -U "$POSTGRES_USER"' | gzip -1 > "$backup_temp"; then
    rm -f -- "$backup_temp"
    die "PostgreSQL backup failed; application containers were not changed."
  fi
  [[ -s "$backup_temp" ]] || die "PostgreSQL backup is empty; application containers were not changed."
  chmod 600 "$backup_temp"
  mv "$backup_temp" "$backup_file"
  echo "Protected PostgreSQL backup created at $backup_file. It will not be automatically restored or deleted."
fi

record_previous_images

# Build the next image-state file separately; the VM's application .env is never modified.
declare -A image_tags=()
if [[ -f "$IMAGE_TAG_FILE" ]]; then
  while IFS='=' read -r key value; do
    [[ -n "$key" && -n "$value" ]] || continue
    image_tags["$key"]="$value"
  done < "$IMAGE_TAG_FILE"
else
  default_tag="$(sed -n 's/^IMAGE_TAG=//p' "$ENV_FILE" | head -n 1)"
  default_tag="${default_tag:-1.0.0}"
  for service in "${SERVICES[@]}"; do
    key="$(image_tag_key "$service")"
    image_tags["$key"]="$default_tag"
  done
fi
image_tags[IMAGE_NAMESPACE]="$GHCR_NAMESPACE"
for service in "${UPDATED_SERVICES[@]}"; do
  key="$(image_tag_key "$service")"
  image_tags["$key"]="$RELEASE_SHA"
done
state_temp="$(mktemp "$ROOT_DIR/.env.evaluation-images.XXXXXX")"
{
  printf 'IMAGE_NAMESPACE=%s\n' "${image_tags[IMAGE_NAMESPACE]}"
  for service in "${SERVICES[@]}"; do
    key="$(image_tag_key "$service")"
    [[ "${image_tags[$key]:-}" =~ ^[0-9a-f]{40}$ || "${image_tags[$key]:-}" =~ ^[A-Za-z0-9_.-]+$ ]] || die "Invalid image tag for $service."
    printf '%s=%s\n' "$key" "${image_tags[$key]}"
  done
} > "$state_temp"
chmod 600 "$state_temp"
deployment_started=1
state_changed=1
mv -f -- "$state_temp" "$IMAGE_TAG_FILE"

echo "Updating the existing $PROJECT Compose project without rebuilding or removing volumes."
compose up -d --no-build

if ! check_stack_health 360; then
  rollback || true
  trap - ERR
  exit 1
fi

deployment_started=0
compose_files_changed=0
echo "Commit $RELEASE_SHA passed all 12 container health checks and the HTTP frontend/API checks."
echo "PostgreSQL and RabbitMQ named volumes were retained. PostgreSQL backup files are retained under $ROOT_DIR/backups/evaluation."
