#!/usr/bin/env bash
set -euo pipefail

START_TIMEOUT_SECS="${SPRAWL_LIGHT_CLIENT_START_TIMEOUT_SECS:-20}"

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
source "$SCRIPT_DIR/sprawl_light_client_service.sh"
ensure_sprawl_light_client_service

HEALTH_URL="$(sprawl_light_client_health_url)"
MAIN_PID="$(systemctl --user show "${SPRAWL_LIGHT_CLIENT_SERVICE_NAME}" -p MainPID --value 2>/dev/null || true)"
mapfile -t EXISTING_PIDS < <(sprawl_light_client_pids)
if [[ "${#EXISTING_PIDS[@]}" -gt 0 ]]; then
  for pid in "${EXISTING_PIDS[@]}"; do
    if [[ -n "$MAIN_PID" && "$MAIN_PID" != "0" && "$pid" == "$MAIN_PID" ]]; then
      continue
    fi
    echo "Unmanaged Sprawl light client already running on pid=$pid"
    echo "Run ../human_client/stop.sh first so the managed service can take over cleanly."
    exit 1
  done
fi

echo "Enabling Sprawl light client service: ${SPRAWL_LIGHT_CLIENT_SERVICE_NAME}"
systemctl --user enable "${SPRAWL_LIGHT_CLIENT_SERVICE_NAME}" >/dev/null
if systemctl --user is-active --quiet "${SPRAWL_LIGHT_CLIENT_SERVICE_NAME}"; then
  echo "Restarting Sprawl light client service: ${SPRAWL_LIGHT_CLIENT_SERVICE_NAME}"
  systemctl --user restart "${SPRAWL_LIGHT_CLIENT_SERVICE_NAME}"
else
  echo "Starting Sprawl light client service: ${SPRAWL_LIGHT_CLIENT_SERVICE_NAME}"
  systemctl --user start "${SPRAWL_LIGHT_CLIENT_SERVICE_NAME}"
fi

for ((i=0; i<START_TIMEOUT_SECS; i++)); do
  if curl -fsS "$HEALTH_URL" >/dev/null 2>&1; then
    PID="$(systemctl --user show "${SPRAWL_LIGHT_CLIENT_SERVICE_NAME}" -p MainPID --value 2>/dev/null || true)"
    echo "Sprawl light client is up (pid=${PID:-unknown}) at $HEALTH_URL"
    echo "Log: $SPRAWL_LIGHT_CLIENT_LOG_FILE"
    exit 0
  fi
  sleep 1
done

echo "Sprawl light client did not become healthy within ${START_TIMEOUT_SECS}s. Recent log:"
systemctl --user status "${SPRAWL_LIGHT_CLIENT_SERVICE_NAME}" --no-pager -n 40 || true
tail -n 80 "$SPRAWL_LIGHT_CLIENT_LOG_FILE" || true
exit 1
