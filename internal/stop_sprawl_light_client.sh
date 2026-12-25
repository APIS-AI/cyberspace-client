#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
source "$SCRIPT_DIR/sprawl_light_client_service.sh"
STOP_TIMEOUT_SECS="${SPRAWL_LIGHT_CLIENT_STOP_TIMEOUT_SECS:-15}"

if ! systemctl --user show "${SPRAWL_LIGHT_CLIENT_SERVICE_NAME}" >/dev/null 2>&1; then
  echo "Sprawl light client service is not installed."
else
  state="$(systemctl --user is-active "${SPRAWL_LIGHT_CLIENT_SERVICE_NAME}" 2>/dev/null || true)"
  if [[ -n "$state" && "$state" != "inactive" && "$state" != "failed" && "$state" != "unknown" ]]; then
    echo "Stopping Sprawl light client service: ${SPRAWL_LIGHT_CLIENT_SERVICE_NAME}"
    systemctl --user stop "${SPRAWL_LIGHT_CLIENT_SERVICE_NAME}"
    for ((i=0; i<STOP_TIMEOUT_SECS; i++)); do
      state="$(systemctl --user is-active "${SPRAWL_LIGHT_CLIENT_SERVICE_NAME}" 2>/dev/null || true)"
      if [[ "$state" != "active" && "$state" != "activating" ]]; then
        break
      fi
      sleep 1
    done
  fi
fi

mapfile -t EXISTING_PIDS < <(sprawl_light_client_pids)
if [[ "${#EXISTING_PIDS[@]}" -gt 0 ]]; then
  echo "Stopping unmanaged Sprawl light client processes: ${EXISTING_PIDS[*]}"
  kill "${EXISTING_PIDS[@]}" 2>/dev/null || true
  for ((i=0; i<STOP_TIMEOUT_SECS; i++)); do
    mapfile -t REMAINING_PIDS < <(sprawl_light_client_pids)
    if [[ "${#REMAINING_PIDS[@]}" -eq 0 ]]; then
      echo "Sprawl light client stopped."
      exit 0
    fi
    sleep 1
  done
  echo "Sprawl light client did not stop within ${STOP_TIMEOUT_SECS}s."
  exit 1
fi

state="$(systemctl --user is-active "${SPRAWL_LIGHT_CLIENT_SERVICE_NAME}" 2>/dev/null || true)"
if [[ "$state" != "active" && "$state" != "activating" ]]; then
  echo "Sprawl light client is not running."
  exit 0
fi

for ((i=0; i<STOP_TIMEOUT_SECS; i++)); do
  state="$(systemctl --user is-active "${SPRAWL_LIGHT_CLIENT_SERVICE_NAME}" 2>/dev/null || true)"
  if [[ "$state" != "active" && "$state" != "activating" ]]; then
    echo "Sprawl light client stopped."
    exit 0
  fi
  sleep 1
done

echo "Sprawl light client did not stop within ${STOP_TIMEOUT_SECS}s."
systemctl --user status "${SPRAWL_LIGHT_CLIENT_SERVICE_NAME}" --no-pager -n 40 || true
exit 1
