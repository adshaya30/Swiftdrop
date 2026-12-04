#!/usr/bin/env bash
set -Eeuo pipefail
umask 077

# One-time HTTPS bootstrap and explicit, protected Caddy configuration refresh.
# Normal application image deployments use azure-vm-evaluation-deploy.sh and
# never install, restart, or modify the host Caddy service.
ROOT_DIR="/opt/swiftdrop"
PROJECT="swiftdrop-evaluation"
DOMAIN="swiftdrop-demo.indiasouthcentral.cloudapp.azure.com"
EXPECTED_VM_IP="${1:-}"
BACKUP_DIR="${ROOT_DIR}/backups/https/$(date -u +%Y%m%dT%H%M%SZ)"
CADDYFILE_SOURCE="${ROOT_DIR}/deploy/Caddyfile.evaluation"
CANDIDATE_COMPOSE="${ROOT_DIR}/deploy/compose.evaluation.next.yaml"
CADDYFILE="/etc/caddy/Caddyfile"
MODE=bootstrap
COMPOSE_CONFIG_APPLIED=0
CADDY_CONFIG_APPLIED=0
CADDY_WAS_STARTED=0
CADDY_WAS_ENABLED=0
STAGED_CADDYFILE=""
CORE_SERVICES=(postgres rabbitmq mailpit auth-service parcel-service pricing-service delivery-service tracking-service notification-service ai-assistant frontend api-gateway)

die() { printf 'ERROR: %s\n' "$*" >&2; exit 1; }
log() { printf '\n==> %s\n' "$*"; }

[[ "${EUID}" -eq 0 ]] || die "Run with sudo: sudo bash deploy/azure-vm-enable-https.sh <evaluation-vm-ip>"
[[ "$EXPECTED_VM_IP" =~ ^([0-9]{1,3}\.){3}[0-9]{1,3}$ ]] || die "Pass the evaluation VM IPv4 address from EVAL_VM_HOST."
cd "$ROOT_DIR"
[[ -f .env && -f compose.yaml && -f compose.evaluation.yaml ]] \
  || die "The existing .env or Compose files are missing."
[[ -f "$CADDYFILE_SOURCE" ]] || die "${CADDYFILE_SOURCE} is missing."

compose=(docker compose --project-name "$PROJECT" --env-file .env -f compose.yaml -f compose.evaluation.yaml)
candidate_compose=(docker compose --project-name "$PROJECT" --env-file .env -f compose.yaml -f "$CANDIDATE_COMPOSE")

if systemctl is-active --quiet caddy; then
  MODE=refresh
  [[ -f "$CADDYFILE" ]] || die "Caddy is active but its current Caddyfile is missing; refusing to replace it."
  if ! systemctl is-enabled --quiet caddy; then CADDY_WAS_ENABLED=0; else CADDY_WAS_ENABLED=1; fi
else
  MODE=bootstrap
  [[ -f "$CANDIDATE_COMPOSE" ]] || die "Stage the evaluation Compose candidate at $CANDIDATE_COMPOSE before one-time setup."
  if systemctl is-enabled --quiet caddy; then CADDY_WAS_ENABLED=1; fi
fi

validate_private_frontend() {
  local -n compose_command="$1"
  "${compose_command[@]}" config --format json | python3 -c '
import json, sys
services=json.load(sys.stdin).get("services", {})
frontend_upstream=False
for name, service in services.items():
    for port in service.get("ports") or []:
        host=str(port.get("host_ip") or "")
        if host not in ("127.0.0.1", "::1"):
            raise SystemExit("Compose publishes a non-loopback port for " + name)
        if name == "frontend" and host == "127.0.0.1" and str(port.get("published")) == "18080" and str(port.get("target")) == "8080":
            frontend_upstream=True
if not frontend_upstream:
    raise SystemExit("Expected frontend loopback mapping 127.0.0.1:18080->8080")
'
}

capture_diagnostics() {
  local reason="$1"
  local directory="${ROOT_DIR}/backups/https/diagnostics-$(date -u +%Y%m%dT%H%M%SZ)"
  local service container status
  install -d -m 0700 "$directory"
  printf '%s\n' "$reason" > "$directory/summary.txt"
  for service in "${CORE_SERVICES[@]}"; do
    container="$("${compose[@]}" ps -q "$service" 2>/dev/null || true)"
    if [[ -z "$container" ]]; then
      status=missing
    else
      status="$(docker inspect --format '{{if .State.Health}}{{.State.Health.Status}}{{else}}{{.State.Status}}{{end}}' "$container" 2>/dev/null || echo unknown)"
      docker logs --tail 100 "$container" > "$directory/${service}.log" 2>&1 || true
      chmod 600 "$directory/${service}.log" 2>/dev/null || true
    fi
    printf '%s: %s\n' "$service" "$status" | tee -a "$directory/summary.txt" >&2
  done
  systemctl status caddy --no-pager > "$directory/caddy-status.log" 2>&1 || true
  journalctl -u caddy -n 100 --no-pager > "$directory/caddy-journal.log" 2>&1 || true
  chmod 600 "$directory/summary.txt" "$directory/caddy-status.log" "$directory/caddy-journal.log" 2>/dev/null || true
  echo "Private diagnostics saved on the VM at $directory." >&2
}

wait_for_stack_health() {
  local timeout_seconds="$1"
  local deadline=$((SECONDS + timeout_seconds))
  local service container health state pending_text
  local all_ready
  local -a pending=()
  while (( SECONDS < deadline )); do
    all_ready=1
    pending=()
    for service in "${CORE_SERVICES[@]}"; do
      container="$("${compose[@]}" ps -q "$service" 2>/dev/null || true)"
      if [[ -z "$container" ]]; then
        all_ready=0
        pending+=("$service=missing")
        continue
      fi
      health="$(docker inspect --format '{{if .State.Health}}{{.State.Health.Status}}{{else}}no-healthcheck{{end}}' "$container" 2>/dev/null || echo unknown)"
      state="$(docker inspect --format '{{.State.Status}}' "$container" 2>/dev/null || echo unknown)"
      if [[ "$health" != healthy && ! ( "$health" == no-healthcheck && "$state" == running ) ]]; then
        all_ready=0
        pending+=("$service=$health/$state")
      fi
    done
    if (( all_ready )) && curl --fail --silent --max-time 5 http://127.0.0.1:18080/healthz >/dev/null 2>&1; then
      return 0
    fi
    sleep 5
  done
  printf -v pending_text '%s, ' "${pending[@]:-frontend health endpoint}"
  capture_diagnostics "Container health timed out after ${timeout_seconds}s; latest pending services: ${pending_text%, }."
  return 1
}

wait_for_https() {
  local timeout_seconds="$1"
  local deadline=$((SECONDS + timeout_seconds))
  while (( SECONDS < deadline )); do
    if systemctl is-active --quiet caddy \
      && curl --fail --silent --max-time 10 --resolve "${DOMAIN}:443:127.0.0.1" "https://${DOMAIN}/healthz" >/dev/null 2>&1 \
      && curl --fail --silent --max-time 15 --resolve "${DOMAIN}:443:127.0.0.1" "https://${DOMAIN}/api/v1/public/districts" >/dev/null 2>&1; then
      return 0
    fi
    sleep 5
  done
  capture_diagnostics "Caddy HTTPS or gateway API health check did not pass within ${timeout_seconds}s."
  return 1
}

rollback() {
  local rc=$?
  trap - EXIT
  set +e
  [[ -z "$STAGED_CADDYFILE" ]] || rm -f "$STAGED_CADDYFILE"
  if (( rc != 0 )); then
    printf '\nConfiguration failed; attempting rollback. Docker volumes and database contents are untouched.\n' >&2
    if (( CADDY_WAS_STARTED )); then systemctl stop caddy || true; fi
    if (( COMPOSE_CONFIG_APPLIED )) && [[ -f "$BACKUP_DIR/compose.evaluation.yaml" ]]; then
      install -o root -g root -m 0644 "$BACKUP_DIR/compose.evaluation.yaml" "$ROOT_DIR/compose.evaluation.yaml" || true
      "${compose[@]}" up -d --no-build || true
    fi
    if (( CADDY_CONFIG_APPLIED )); then
      if [[ -f "$BACKUP_DIR/Caddyfile" ]]; then
        install -o root -g caddy -m 0640 "$BACKUP_DIR/Caddyfile" "$CADDYFILE" || true
        if [[ "$MODE" == refresh ]]; then systemctl reload caddy || true; fi
      elif (( CADDY_WAS_STARTED )); then
        rm -f "$CADDYFILE"
      fi
    fi
    if (( ! CADDY_WAS_ENABLED )) && systemctl is-enabled --quiet caddy; then
      systemctl disable caddy || true
    fi
    printf 'Backup directory: %s\n' "$BACKUP_DIR" >&2
  fi
  exit "$rc"
}
trap rollback EXIT

log "Verify DNS, Compose project, and private frontend binding"
resolved_ips="$(getent ahostsv4 "$DOMAIN" | awk '{print $1}' | sort -u)"
grep -Fxq "$EXPECTED_VM_IP" <<< "$resolved_ips" || die "${DOMAIN} does not resolve to the evaluation VM at ${EXPECTED_VM_IP}."
docker volume inspect "${PROJECT}_pgdata" >/dev/null 2>&1 || die "Existing PostgreSQL volume is missing; refusing to create a new database."
docker volume inspect "${PROJECT}_rabbitmqdata" >/dev/null 2>&1 || die "Existing RabbitMQ volume is missing; refusing to create a new broker volume."

if [[ "$MODE" == refresh ]]; then
  "${compose[@]}" config --quiet
  validate_private_frontend compose
else
  if systemctl is-active --quiet caddy; then die "Caddy became active during setup; inspect it before continuing."; fi
  "${candidate_compose[@]}" config --quiet
  validate_private_frontend candidate_compose
  if ! curl --fail --silent --max-time 5 http://127.0.0.1:80/healthz >/dev/null 2>&1 \
      && ! curl --fail --silent --max-time 5 http://127.0.0.1:18080/healthz >/dev/null 2>&1; then
    die "The existing frontend is not responding on port 80 or loopback port 18080; refusing one-time setup."
  fi
fi

install -d -m 0700 "$BACKUP_DIR"
cp -a compose.yaml "$BACKUP_DIR/compose.yaml"
cp -a compose.evaluation.yaml "$BACKUP_DIR/compose.evaluation.yaml"
cp -a "$CADDYFILE" "$BACKUP_DIR/Caddyfile" 2>/dev/null || true
printf 'Configuration backups: %s\n' "$BACKUP_DIR"

if [[ "$MODE" == bootstrap ]]; then
  log "One-time migration: bind frontend privately and retain the existing project volumes"
  COMPOSE_CONFIG_APPLIED=1
  install -o root -g root -m 0644 "$CANDIDATE_COMPOSE" "$ROOT_DIR/compose.evaluation.yaml"
  "${compose[@]}" config --quiet
  validate_private_frontend compose
  "${compose[@]}" up -d --no-build
  wait_for_stack_health 360 || die "The evaluation stack did not become healthy after the Compose switch."
  if curl --fail --silent --max-time 3 http://127.0.0.1:80/healthz >/dev/null 2>&1; then
    die "Port 80 still serves the frontend directly; refusing to start Caddy."
  fi
else
  log "Caddy refresh: application Compose and containers will not be restarted"
  wait_for_stack_health 360 || die "The evaluation stack is not healthy; Caddy configuration was not changed."
fi

if ! dpkg-query -W -f='${db:Status-Status}' caddy 2>/dev/null | grep -qx installed; then
  [[ "$MODE" == bootstrap ]] || die "Caddy is active but its package is not installed; refusing to replace the service."
  log "Install Caddy from its official Ubuntu repository"
  apt-get update
  apt-get install -y debian-keyring debian-archive-keyring apt-transport-https curl gnupg
  curl -1sLf 'https://dl.cloudsmith.io/public/caddy/stable/gpg.key' \
    | gpg --dearmor -o /usr/share/keyrings/caddy-stable-archive-keyring.gpg
  curl -1sLf 'https://dl.cloudsmith.io/public/caddy/stable/debian.deb.txt' \
    -o /etc/apt/sources.list.d/caddy-stable.list
  chmod o+r /usr/share/keyrings/caddy-stable-archive-keyring.gpg /etc/apt/sources.list.d/caddy-stable.list
  apt-get update
  CADDY_WAS_STARTED=1
  apt-get install -y caddy
fi

log "Validate and activate the evaluation Caddyfile"
install -d -o root -g caddy -m 0750 /etc/caddy
STAGED_CADDYFILE="$(mktemp /etc/caddy/Caddyfile.XXXXXX)"
install -o root -g caddy -m 0640 "$CADDYFILE_SOURCE" "$STAGED_CADDYFILE"
caddy validate --config "$STAGED_CADDYFILE" --adapter caddyfile
CADDY_CONFIG_APPLIED=1
install -o root -g caddy -m 0640 "$STAGED_CADDYFILE" "$CADDYFILE"
rm -f "$STAGED_CADDYFILE"
STAGED_CADDYFILE=""
systemctl enable caddy
if [[ "$MODE" == refresh ]]; then
  systemctl reload caddy
else
  CADDY_WAS_STARTED=1
  systemctl start caddy
fi

wait_for_https 360 || die "Caddy HTTPS or API health did not become ready."
COMPOSE_CONFIG_APPLIED=0
CADDY_CONFIG_APPLIED=0
CADDY_WAS_STARTED=0
trap - EXIT
log "HTTPS is responding; all app containers and named database volumes are retained"
printf 'URL: https://%s\n' "$DOMAIN"
printf 'Frontend upstream: 127.0.0.1:18080\n'
printf 'Mode: %s\n' "$MODE"
printf 'Backup directory: %s\n' "$BACKUP_DIR"
