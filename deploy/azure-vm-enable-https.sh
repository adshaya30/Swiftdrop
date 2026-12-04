#!/usr/bin/env bash
set -Eeuo pipefail
umask 077

# Safely update the existing Docker-managed evaluation Caddy configuration.
# This script never starts, stops, or recreates the Caddy container.
ROOT_DIR=/opt/swiftdrop
PROJECT=swiftdrop-evaluation
DOMAIN=swiftdrop-demo.indiasouthcentral.cloudapp.azure.com
EXPECTED_VM_IP="${1:-}"
CANDIDATE_CADDYFILE="${2:-}"
STAGED_EVALUATION_COMPOSE="${3:-}"
COMPOSE_FILE="$ROOT_DIR/compose.evaluation.yaml"
CADDYFILE_SOURCE="$ROOT_DIR/deploy/Caddyfile.evaluation"
BACKUP_DIR="$ROOT_DIR/backups/https/$(date -u +%Y%m%dT%H%M%SZ)-$$"
CADDY_CONTAINER=""
CADDY_CANDIDATE_IN_CONTAINER=""
CADDY_CONFIG_APPLIED=0
COMPOSE_CONFIG_APPLIED=0
CORE_SERVICES=(postgres rabbitmq mailpit auth-service parcel-service pricing-service delivery-service tracking-service notification-service ai-assistant frontend api-gateway)

die() { printf 'ERROR: %s\n' "$*" >&2; exit 1; }
log() { printf '\n==> %s\n' "$*"; }

[[ "${EUID}" -eq 0 ]] || die "Run with sudo: sudo bash deploy/azure-vm-enable-https.sh <evaluation-vm-ip> <candidate-caddyfile> <staged-compose-evaluation>"
[[ "$EXPECTED_VM_IP" =~ ^([0-9]{1,3}\.){3}[0-9]{1,3}$ ]] || die "Pass the evaluation VM IPv4 address from EVAL_VM_HOST."
[[ -f "$CANDIDATE_CADDYFILE" && -f "$STAGED_EVALUATION_COMPOSE" ]] || die "Staged Caddyfile or Compose file is missing."
[[ "$(realpath "$CANDIDATE_CADDYFILE")" != "$(realpath "$CADDYFILE_SOURCE")" ]] || die "The candidate Caddyfile must be separate from the live mounted file."
cd "$ROOT_DIR"
[[ -f .env && -f compose.yaml && -f "$COMPOSE_FILE" && -f "$CADDYFILE_SOURCE" ]] \
  || die "The existing environment, Compose files, or mounted Caddyfile are missing."

command -v docker >/dev/null || die "Docker is unavailable."
command -v curl >/dev/null || die "curl is unavailable."
command -v python3 >/dev/null || die "python3 is unavailable."
docker compose version >/dev/null 2>&1 || die "Docker Compose is unavailable."

compose=(docker compose --project-name "$PROJECT" --env-file .env -f compose.yaml -f "$COMPOSE_FILE")

validate_compose() {
  "${compose[@]}" config --format json | python3 -c '
import json, os, sys

services = json.load(sys.stdin).get("services", {})
frontend = services.get("frontend")
caddy = services.get("caddy")
if frontend is None or caddy is None:
    raise SystemExit("Evaluation Compose must define frontend and caddy services")
if frontend.get("ports"):
    raise SystemExit("Evaluation frontend must not publish host ports")
for name in ("frontend", "caddy"):
    if "swiftdrop-net" not in (services[name].get("networks") or {}):
        raise SystemExit("Evaluation " + name + " must join the application network")
if caddy.get("image") != "caddy:2-alpine":
    raise SystemExit("Evaluation Caddy must use the existing caddy:2-alpine image")

caddy_ports = set()
caddy_port_count = 0
for port in caddy.get("ports") or []:
    target = str(port.get("target"))
    published = str(port.get("published"))
    mapping = (target, published, port.get("protocol", "tcp"))
    if mapping not in {("80", "80", "tcp"), ("443", "443", "tcp"), ("443", "443", "udp")}:
        raise SystemExit("Evaluation Caddy may publish only TCP 80/443 and UDP 443")
    caddy_ports.add(mapping)
    caddy_port_count += 1
if caddy_ports != {("80", "80", "tcp"), ("443", "443", "tcp"), ("443", "443", "udp")} or caddy_port_count != 3:
    raise SystemExit("Evaluation Caddy must retain TCP host mappings 80:80, 443:443 and UDP 443:443")

mounts = {str(v.get("target")): v for v in caddy.get("volumes") or []}
expected_file = os.path.realpath("deploy/Caddyfile.evaluation")
caddyfile = mounts.get("/etc/caddy/Caddyfile", {})
if caddyfile.get("type") != "bind" or not caddyfile.get("read_only") \
        or os.path.realpath(str(caddyfile.get("source", ""))) != expected_file:
    raise SystemExit("Caddy must retain the read-only evaluation Caddyfile bind mount")
for target, source in (("/data", "caddy_data"), ("/config", "caddy_config")):
    volume = mounts.get(target, {})
    if volume.get("type") != "volume" or volume.get("source") not in (source, "swiftdrop-evaluation_" + source):
        raise SystemExit("Caddy named volume mapping changed for " + target)

for name, service in services.items():
    if name == "caddy":
        continue
    for port in service.get("ports") or []:
        if str(port.get("host_ip") or "") not in ("127.0.0.1", "::1"):
            raise SystemExit("Application service " + name + " is not loopback-bound")
'
}

validate_caddy_runtime() {
  local inspect_data
  inspect_data="$(docker inspect --format '{{json .Config.Labels}}|{{json .HostConfig.PortBindings}}|{{json .Mounts}}|{{.State.Running}}|{{.Config.Image}}' "$CADDY_CONTAINER")" \
    || die "Could not inspect the existing Caddy container."
  python3 - "$PROJECT" "$CADDYFILE_SOURCE" "$inspect_data" <<'PY'
import json
import os
import sys

project, caddyfile_path, raw = sys.argv[1:]
labels_raw, bindings_raw, mounts_raw, running, image = raw.split("|", 4)
labels = json.loads(labels_raw)
bindings = json.loads(bindings_raw) or {}
mounts = json.loads(mounts_raw) or []
if labels.get("com.docker.compose.project") != project or labels.get("com.docker.compose.service") != "caddy":
    raise SystemExit("The running Caddy container does not belong to the evaluation Compose project")
if running != "true" or image != "caddy:2-alpine":
    raise SystemExit("The existing evaluation Caddy container is not running the expected image")
active_bindings = {}
for target, entries in bindings.items():
    active_entries = [
        entry for entry in (entries or [])
        if isinstance(entry, dict) and entry.get("HostPort") not in (None, "")
    ]
    if active_entries:
        active_bindings[target] = active_entries

expected_bindings = {"80/tcp": "80", "443/tcp": "443", "443/udp": "443"}
unexpected = sorted(set(active_bindings) - set(expected_bindings))
if unexpected:
    raise SystemExit("Unexpected active Caddy host port mapping(s): " + ", ".join(unexpected))
for target, expected in expected_bindings.items():
    entries = active_bindings.get(target, [])
    if not entries:
        raise SystemExit("Missing active host mapping for " + target + "; expected host port " + expected)
    if len(entries) != 1:
        raise SystemExit("Expected exactly one active host mapping for " + target + "; found " + str(len(entries)))
    actual = str(entries[0].get("HostPort"))
    if actual != expected:
        raise SystemExit("Incorrect host port for " + target + ": expected " + expected + ", found " + actual)

by_target = {mount.get("Destination"): mount for mount in mounts}
caddyfile = by_target.get("/etc/caddy/Caddyfile", {})
if caddyfile.get("Type") != "bind" or caddyfile.get("RW") is not False \
        or os.path.realpath(caddyfile.get("Source", "")) != os.path.realpath(caddyfile_path):
    raise SystemExit("The live Caddyfile mount does not match the protected host path")
for target, volume in (("/data", project + "_caddy_data"), ("/config", project + "_caddy_config")):
    mount = by_target.get(target, {})
    if mount.get("Type") != "volume" or mount.get("Name") != volume:
        raise SystemExit("The existing Caddy named volume mapping changed for " + target)
PY
}

capture_diagnostics() {
  local reason="$1"
  local directory="$ROOT_DIR/backups/https/diagnostics-$(date -u +%Y%m%dT%H%M%SZ)"
  local service container status
  install -d -m 0700 "$directory"
  printf '%s\n' "$reason" > "$directory/summary.txt"
  for service in "${CORE_SERVICES[@]}" caddy; do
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
  chmod 600 "$directory/summary.txt" 2>/dev/null || true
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
    for service in "${CORE_SERVICES[@]}" caddy; do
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
    if (( all_ready )) && curl --fail --silent --max-time 5 --resolve "${DOMAIN}:443:127.0.0.1" "https://${DOMAIN}/healthz" >/dev/null 2>&1; then
      return 0
    fi
    sleep 5
  done
  printf -v pending_text '%s, ' "${pending[@]:-Caddy HTTPS health}"
  capture_diagnostics "Container health timed out after ${timeout_seconds}s; latest pending services: ${pending_text%, }."
  return 1
}

wait_for_https() {
  local timeout_seconds="$1"
  local deadline=$((SECONDS + timeout_seconds))
  while (( SECONDS < deadline )); do
    if [[ "$(docker inspect --format '{{.State.Running}}' "$CADDY_CONTAINER" 2>/dev/null || true)" == true ]] \
      && curl --fail --silent --max-time 10 --resolve "${DOMAIN}:443:127.0.0.1" "https://${DOMAIN}/healthz" >/dev/null 2>&1 \
      && curl --fail --silent --max-time 15 --resolve "${DOMAIN}:443:127.0.0.1" "https://${DOMAIN}/api/v1/public/districts" >/dev/null 2>&1; then
      return 0
    fi
    sleep 5
  done
  capture_diagnostics "Docker-managed Caddy HTTPS or API health check did not pass within ${timeout_seconds}s."
  return 1
}

rollback() {
  local rc=$?
  local status=0
  trap - EXIT
  set +e
  if (( rc != 0 )); then
    printf '\nConfiguration failed; restoring the previous evaluation Compose file and Caddyfile. Docker containers and volumes are retained.\n' >&2
    if (( CADDY_CONFIG_APPLIED )); then
      cat "$BACKUP_DIR/Caddyfile.evaluation" > "$CADDYFILE_SOURCE" || status=1
      docker cp "$BACKUP_DIR/Caddyfile.evaluation" "$CADDY_CONTAINER:$CADDY_CANDIDATE_IN_CONTAINER" >/dev/null 2>&1 || status=1
      docker exec "$CADDY_CONTAINER" caddy validate --config "$CADDY_CANDIDATE_IN_CONTAINER" --adapter caddyfile >/dev/null 2>&1 || status=1
      docker exec "$CADDY_CONTAINER" caddy reload --config /etc/caddy/Caddyfile --adapter caddyfile || status=1
      wait_for_https 90 || status=1
    fi
    if (( COMPOSE_CONFIG_APPLIED )); then
      install -o root -g root -m 0644 "$BACKUP_DIR/compose.evaluation.yaml" "$COMPOSE_FILE" || status=1
    fi
    printf 'Backup directory: %s\n' "$BACKUP_DIR" >&2
    (( status == 0 )) || printf 'Rollback needs operator attention; inspect the saved backup and Caddy container logs.\n' >&2
  fi
  if [[ -n "$CADDY_CONTAINER" && -n "$CADDY_CANDIDATE_IN_CONTAINER" ]]; then
    docker exec "$CADDY_CONTAINER" rm -f "$CADDY_CANDIDATE_IN_CONTAINER" >/dev/null 2>&1 || true
  fi
  exit "$rc"
}

log "Verify evaluation DNS, persistent volumes, and current Docker Caddy"
resolved_ips="$(getent ahostsv4 "$DOMAIN" | awk '{print $1}' | sort -u)"
grep -Fxq "$EXPECTED_VM_IP" <<< "$resolved_ips" || die "${DOMAIN} does not resolve to the evaluation VM at ${EXPECTED_VM_IP}."
for volume in "${PROJECT}_pgdata" "${PROJECT}_rabbitmqdata" "${PROJECT}_caddy_data" "${PROJECT}_caddy_config"; do
  docker volume inspect "$volume" >/dev/null 2>&1 || die "Expected persistent volume $volume is missing; refusing to create a new volume."
done

[[ -f "$STAGED_EVALUATION_COMPOSE" ]] || die "Staged evaluation Compose file is missing."
install -d -m 0700 "$BACKUP_DIR"
cp -a "$COMPOSE_FILE" "$BACKUP_DIR/compose.evaluation.yaml"
cp -a "$CADDYFILE_SOURCE" "$BACKUP_DIR/Caddyfile.evaluation"
trap rollback EXIT

log "Apply and validate the evaluation Compose definition without recreating containers"
COMPOSE_CONFIG_APPLIED=1
install -o root -g root -m 0644 "$STAGED_EVALUATION_COMPOSE" "$COMPOSE_FILE"
validate_compose

CADDY_CONTAINER="$("${compose[@]}" ps -q caddy)"
[[ -n "$CADDY_CONTAINER" && "$CADDY_CONTAINER" != *$'\n'* ]] || die "Could not identify exactly one running evaluation Caddy container."
validate_caddy_runtime

CADDY_CANDIDATE_IN_CONTAINER="/tmp/Caddyfile.evaluation.candidate.$$"
docker cp "$CANDIDATE_CADDYFILE" "$CADDY_CONTAINER:$CADDY_CANDIDATE_IN_CONTAINER" >/dev/null
log "Validate the staged Caddyfile inside the existing Caddy container"
docker exec "$CADDY_CONTAINER" caddy validate --config "$CADDY_CANDIDATE_IN_CONTAINER" --adapter caddyfile

log "Verify the application stack before reloading Caddy"
wait_for_stack_health 180 || die "The existing evaluation stack is not healthy; Caddy configuration was not changed."

log "Backed-up Caddyfile; update the mounted file in place and reload the existing container"
CADDY_CONFIG_APPLIED=1
cat "$CANDIDATE_CADDYFILE" > "$CADDYFILE_SOURCE"
docker exec "$CADDY_CONTAINER" caddy reload --config /etc/caddy/Caddyfile --adapter caddyfile
wait_for_https 180 || die "Docker-managed Caddy HTTPS or API health did not become ready."

COMPOSE_CONFIG_APPLIED=0
CADDY_CONFIG_APPLIED=0
trap - EXIT
docker exec "$CADDY_CONTAINER" rm -f "$CADDY_CANDIDATE_IN_CONTAINER" >/dev/null 2>&1 || true
log "Docker-managed Caddy reloaded successfully; its container, host ports, and named volumes were retained"
printf 'URL: https://%s\n' "$DOMAIN"
printf 'Caddy container: %s\n' "$CADDY_CONTAINER"
printf 'Caddyfile: %s\n' "$CADDYFILE_SOURCE"
printf 'Backup directory: %s\n' "$BACKUP_DIR"
