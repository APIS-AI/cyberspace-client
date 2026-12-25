#!/usr/bin/env bash
set -euo pipefail

START_TIMEOUT_SECS="${SPRAWL_AGENT_CLIENT_START_TIMEOUT_SECS:-20}"

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
source "$SCRIPT_DIR/sprawl_agent_client_service.sh"
ensure_sprawl_agent_client_service

HEALTH_URL="$(sprawl_agent_client_health_url)"
MAIN_PID="$(systemctl --user show "${SPRAWL_AGENT_CLIENT_SERVICE_NAME}" -p MainPID --value 2>/dev/null || true)"
mapfile -t EXISTING_PIDS < <(sprawl_agent_client_pids)
if [[ "${#EXISTING_PIDS[@]}" -gt 0 ]]; then
  for pid in "${EXISTING_PIDS[@]}"; do
    if [[ -n "$MAIN_PID" && "$MAIN_PID" != "0" && "$pid" == "$MAIN_PID" ]]; then
      continue
    fi
    echo "Unmanaged Sprawl agent client already running on pid=$pid"
    echo "Run ../agent_client/stop.sh first so the managed service can take over cleanly."
    exit 1
  done
fi

if systemctl --user cat "${SPRAWL_AGENT_CLIENT_SERVICE_NAME}" >/dev/null 2>&1; then
  echo "Enabling Sprawl agent client service: ${SPRAWL_AGENT_CLIENT_SERVICE_NAME}"
  systemctl --user enable "${SPRAWL_AGENT_CLIENT_SERVICE_NAME}" >/dev/null
  if systemctl --user is-active --quiet "${SPRAWL_AGENT_CLIENT_SERVICE_NAME}"; then
    echo "Restarting Sprawl agent client service: ${SPRAWL_AGENT_CLIENT_SERVICE_NAME}"
    systemctl --user restart "${SPRAWL_AGENT_CLIENT_SERVICE_NAME}"
  else
    echo "Starting Sprawl agent client service: ${SPRAWL_AGENT_CLIENT_SERVICE_NAME}"
    systemctl --user start "${SPRAWL_AGENT_CLIENT_SERVICE_NAME}"
  fi
else
  echo "Starting transient Sprawl agent client service: ${SPRAWL_AGENT_CLIENT_SERVICE_NAME}"
  if systemctl --user is-active --quiet "${SPRAWL_AGENT_CLIENT_SERVICE_NAME}"; then
    systemctl --user stop "${SPRAWL_AGENT_CLIENT_SERVICE_NAME}" || true
  fi
  systemd-run \
    --user \
    --unit="${SPRAWL_AGENT_CLIENT_SERVICE_NAME}" \
    --same-dir \
    --property="WorkingDirectory=${SPRAWL_AGENT_CLIENT_REPO_ROOT}" \
    --setenv=PYTHONUNBUFFERED=1 \
    --setenv="SPRAWL_CLIENT_CONFIG=${SPRAWL_AGENT_CLIENT_CONFIG_PATH}" \
    "${SPRAWL_AGENT_CLIENT_PYTHON_BIN}" \
    "${SPRAWL_AGENT_CLIENT_REPO_ROOT}/src/sprawl_agent_client_server.py" >/dev/null
fi

for ((i=0; i<START_TIMEOUT_SECS; i++)); do
  if curl -fsS "$HEALTH_URL" >/dev/null 2>&1; then
    PID="$(systemctl --user show "${SPRAWL_AGENT_CLIENT_SERVICE_NAME}" -p MainPID --value 2>/dev/null || true)"
    echo "Sprawl agent client is up (pid=${PID:-unknown}) at $HEALTH_URL"
    echo "Log: $SPRAWL_AGENT_CLIENT_LOG_FILE"
    exit 0
  fi
  sleep 1
done

echo "Sprawl agent client did not become healthy within ${START_TIMEOUT_SECS}s. Recent log:"
systemctl --user status "${SPRAWL_AGENT_CLIENT_SERVICE_NAME}" --no-pager -n 40 || true
tail -n 80 "$SPRAWL_AGENT_CLIENT_LOG_FILE" || true
exit 1
