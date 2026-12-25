#!/usr/bin/env bash
set -euo pipefail

SPRAWL_AGENT_CLIENT_SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SPRAWL_AGENT_CLIENT_REPO_ROOT="$(cd "${SPRAWL_AGENT_CLIENT_SCRIPT_DIR}/.." && pwd)"
source "$SPRAWL_AGENT_CLIENT_REPO_ROOT/util/sprawl_client_config_paths.sh"

_sprawl_agent_client_dir_chain_is_trusted() {
  local dir="$1"
  local invoking_uid="$2"
  local is_immediate=1
  local owner mode
  while :; do
    [[ -d "$dir" ]] || return 1
    owner="$(stat -c '%u' -- "$dir" 2>/dev/null)" || return 1
    [[ "$owner" == "0" || "$owner" == "$invoking_uid" ]] || return 1
    mode="$(stat -c '%a' -- "$dir" 2>/dev/null)" || return 1
    # Reject any world-writable directory; allow a root-owned sticky ancestor
    # (such as /tmp 1777) only above the immediate parent directory.
    if (( (8#$mode & 8#0002) != 0 )); then
      if (( is_immediate == 1 )) || [[ "$owner" != "0" ]] || (( (8#$mode & 8#1000) == 0 )); then
        return 1
      fi
    fi
    [[ "$dir" == "/" ]] && break
    dir="$(dirname -- "$dir")"
    is_immediate=0
  done
  return 0
}

_sprawl_agent_client_raw_chain_is_trusted() {
  local path="$1"
  local invoking_uid="$2"
  local current="$path"
  local owner mode is_immediate=1
  while :; do
    [[ -e "$current" || -L "$current" ]] || return 1
    owner="$(stat -c '%u' -- "$current" 2>/dev/null)" || return 1
    [[ "$owner" == "0" || "$owner" == "$invoking_uid" ]] || return 1
    if [[ ! -L "$current" && -d "$current" ]]; then
      mode="$(stat -c '%a' -- "$current" 2>/dev/null)" || return 1
      if (( (8#$mode & 8#0002) != 0 )); then
        if (( is_immediate == 1 )) || [[ "$owner" != "0" ]] || (( (8#$mode & 8#1000) == 0 )); then
          return 1
        fi
      fi
    fi
    [[ "$current" == "/" || "$current" == "." ]] && break
    current="$(dirname -- "$current")"
    is_immediate=0
  done
  return 0
}

_sprawl_agent_client_python_is_trusted() {
  local candidate="$1"
  [[ -n "$candidate" ]] || return 1
  # Reject control characters / quotes to prevent systemd ExecStart= injection.
  [[ "$candidate" != *$'\n'* && "$candidate" != *$'\r'* && "$candidate" != *$'\t'* && "$candidate" != *'"'* ]] || return 1
  [[ -e "$candidate" && -x "$candidate" && ! -d "$candidate" ]] || return 1

  local resolved
  resolved="$(readlink -f -- "$candidate" 2>/dev/null)" || return 1
  [[ -n "$resolved" && "$resolved" == /* && -f "$resolved" && -x "$resolved" ]] || return 1
  [[ "$resolved" != *$'\n'* && "$resolved" != *$'\r'* && "$resolved" != *$'\t'* && "$resolved" != *'"'* ]] || return 1

  local invoking_uid
  invoking_uid="$(id -u)"

  # Verify the raw candidate path (and any intermediate symlinks/dirs) is owned by root or self.
  local candidate_abs="$candidate"
  if [[ "$candidate_abs" != /* ]]; then
    candidate_abs="${PWD}/${candidate_abs}"
  fi
  _sprawl_agent_client_raw_chain_is_trusted "$candidate_abs" "$invoking_uid" || return 1

  # Verify the resolved executable itself is owned by root or self and not world-writable.
  local target_owner target_mode
  target_owner="$(stat -c '%u' -- "$resolved" 2>/dev/null)" || return 1
  [[ "$target_owner" == "0" || "$target_owner" == "$invoking_uid" ]] || return 1
  target_mode="$(stat -c '%a' -- "$resolved" 2>/dev/null)" || return 1
  (( (8#$target_mode & 8#0002) == 0 )) || return 1

  # Verify both the candidate's canonical parent directory and the resolved target's directory chain.
  local candidate_dir resolved_dir
  candidate_dir="$(cd -- "$(dirname -- "$candidate_abs")" 2>/dev/null && pwd -P)" || return 1
  resolved_dir="$(dirname -- "$resolved")"
  _sprawl_agent_client_dir_chain_is_trusted "$candidate_dir" "$invoking_uid" || return 1
  if [[ "$resolved_dir" != "$candidate_dir" ]]; then
    _sprawl_agent_client_dir_chain_is_trusted "$resolved_dir" "$invoking_uid" || return 1
  fi
  return 0
}

_sprawl_agent_client_python_can_run() {
  local candidate="$1"
  _sprawl_agent_client_python_is_trusted "$candidate" || return 1
  "$candidate" - <<'PY' >/dev/null 2>&1
import uvicorn
PY
}

_sprawl_agent_client_user_python_candidates() {
  local home_dir="${HOME:-}"
  local candidate
  [[ -n "$home_dir" && -d "$home_dir" ]] || return 0
  printf '%s\n' "${home_dir}/bin/python"
  for candidate in "${home_dir}"/.pyenv/versions/*/bin/python; do
    if [[ -e "$candidate" ]]; then
      printf '%s\n' "$candidate"
    fi
  done
}

_select_sprawl_agent_client_python() {
  # If SPRAWL_AGENT_CLIENT_PYTHON_BIN is explicitly provided, fail closed if untrusted or unusable.
  if [[ -n "${SPRAWL_AGENT_CLIENT_PYTHON_BIN:-}" ]]; then
    if _sprawl_agent_client_python_can_run "$SPRAWL_AGENT_CLIENT_PYTHON_BIN"; then
      printf '%s\n' "$SPRAWL_AGENT_CLIENT_PYTHON_BIN"
      return 0
    fi
    echo "Explicit SPRAWL_AGENT_CLIENT_PYTHON_BIN is untrusted or cannot import uvicorn: $SPRAWL_AGENT_CLIENT_PYTHON_BIN" >&2
    return 1
  fi

  local candidates=()
  if [[ -n "${KLAW_PYTHON_BIN:-}" ]]; then
    candidates+=("$KLAW_PYTHON_BIN")
  fi
  if [[ -n "${KLAW_REPO_ROOT:-}" ]]; then
    candidates+=("${KLAW_REPO_ROOT}/.venv/bin/python")
  fi
  candidates+=(
    "${SPRAWL_AGENT_CLIENT_REPO_ROOT}/.venv/bin/python"
    "${SPRAWL_AGENT_CLIENT_REPO_ROOT}/../.venv/bin/python"
  )
  local home_candidate
  while IFS= read -r home_candidate; do
    [[ -n "$home_candidate" ]] && candidates+=("$home_candidate")
  done < <(_sprawl_agent_client_user_python_candidates)
  if command -v python >/dev/null 2>&1; then
    candidates+=("$(command -v python)")
  fi
  if command -v python3 >/dev/null 2>&1; then
    candidates+=("$(command -v python3)")
  fi
  candidates+=(
    "/usr/local/bin/python3"
    "/usr/bin/python3"
    "/usr/local/bin/python"
    "/usr/bin/python"
  )

  local candidate
  local -A seen=()
  for candidate in "${candidates[@]}"; do
    [[ -n "$candidate" ]] || continue
    [[ -n "${seen[$candidate]:-}" ]] && continue
    seen["$candidate"]=1
    if _sprawl_agent_client_python_can_run "$candidate"; then
      printf '%s\n' "$candidate"
      return 0
    fi
  done
  echo "No trusted Python with uvicorn available for Sprawl agent client" >&2
  return 1
}

SPRAWL_AGENT_CLIENT_PYTHON_BIN="$(_select_sprawl_agent_client_python)"

_default_agent_client_config_path() {
  local profile="${SPRAWL_AGENT_CLIENT_PROFILE:-default}"
  sprawl_resolve_client_config_path \
    "$profile" \
    "${SPRAWL_AGENT_CLIENT_REPO_ROOT}/sprawl_client_config_${profile}.toml" \
    "${SPRAWL_AGENT_CLIENT_REPO_ROOT}/sprawl_client_config.example.toml"
}

_agent_client_profile_key() {
  CONFIG_PATH="$SPRAWL_AGENT_CLIENT_CONFIG_PATH" "$SPRAWL_AGENT_CLIENT_PYTHON_BIN" - <<'PY'
import os
from pathlib import Path

path = Path(os.environ["CONFIG_PATH"]).expanduser()
stem = path.stem.strip()
parent = path.parent.name.strip()
prefix = "sprawl_client_config_"

if stem.startswith(prefix):
    stem = stem[len(prefix):]

# Canonical team configs live as <profile>/config.toml, so using the file
# stem would collapse every service into "...-config.service".
if stem in {"", "config"} and parent:
    stem = parent

stem = stem or "default"
print(stem)
PY
}

SPRAWL_AGENT_CLIENT_CONFIG_PATH="$(_default_agent_client_config_path)"
SPRAWL_AGENT_CLIENT_PROFILE_KEY="${SPRAWL_AGENT_CLIENT_PROFILE_KEY:-$(_agent_client_profile_key)}"
SPRAWL_AGENT_CLIENT_SERVICE_NAME="${SPRAWL_AGENT_CLIENT_SERVICE_NAME:-cyberspace-agent-client-${SPRAWL_AGENT_CLIENT_PROFILE_KEY}.service}"
SPRAWL_AGENT_CLIENT_UNIT_PATH="${HOME}/.config/systemd/user/${SPRAWL_AGENT_CLIENT_SERVICE_NAME}"
SPRAWL_AGENT_CLIENT_STATE_DIR="${SPRAWL_AGENT_CLIENT_STATE_DIR:-$SPRAWL_AGENT_CLIENT_SCRIPT_DIR/.sprawl_agent_client/${SPRAWL_AGENT_CLIENT_PROFILE_KEY}}"
SPRAWL_AGENT_CLIENT_LOG_DIR="${SPRAWL_AGENT_CLIENT_LOG_DIR:-$SPRAWL_AGENT_CLIENT_STATE_DIR/logs}"
SPRAWL_AGENT_CLIENT_RUN_DIR="${SPRAWL_AGENT_CLIENT_RUN_DIR:-$SPRAWL_AGENT_CLIENT_STATE_DIR/run}"
SPRAWL_AGENT_CLIENT_LOG_FILE="${SPRAWL_AGENT_CLIENT_LOG_FILE:-${SPRAWL_AGENT_CLIENT_LOG_DIR}/sprawl_agent_client.service.log}"

ensure_sprawl_agent_client_service() {
  _sprawl_agent_client_python_is_trusted "$SPRAWL_AGENT_CLIENT_PYTHON_BIN" || {
    echo "Refusing to write systemd unit with untrusted Python: $SPRAWL_AGENT_CLIENT_PYTHON_BIN" >&2
    return 1
  }
  mkdir -p "${HOME}/.config/systemd/user" "$SPRAWL_AGENT_CLIENT_LOG_DIR" "$SPRAWL_AGENT_CLIENT_RUN_DIR"
  cat >"$SPRAWL_AGENT_CLIENT_UNIT_PATH" <<EOF
[Unit]
Description=Sprawl Agent Client (${SPRAWL_AGENT_CLIENT_PROFILE_KEY})
After=network.target
StartLimitIntervalSec=120
StartLimitBurst=5

[Service]
Type=simple
WorkingDirectory=$SPRAWL_AGENT_CLIENT_REPO_ROOT
ExecStart="$SPRAWL_AGENT_CLIENT_PYTHON_BIN" "$SPRAWL_AGENT_CLIENT_REPO_ROOT/src/sprawl_agent_client_server.py"
TimeoutStopSec=90
Restart=always
RestartSec=5
Environment=PYTHONUNBUFFERED=1
Environment=SPRAWL_CLIENT_CONFIG=$SPRAWL_AGENT_CLIENT_CONFIG_PATH
StandardOutput=append:$SPRAWL_AGENT_CLIENT_LOG_FILE
StandardError=append:$SPRAWL_AGENT_CLIENT_LOG_FILE

[Install]
WantedBy=default.target
EOF
  systemctl --user daemon-reload
}

sprawl_agent_client_health_url() {
  CONFIG_PATH="$SPRAWL_AGENT_CLIENT_CONFIG_PATH" "$SPRAWL_AGENT_CLIENT_PYTHON_BIN" - <<'PY'
import os
import tomllib
from pathlib import Path

config_path = Path(os.environ["CONFIG_PATH"]).expanduser()
raw = tomllib.loads(config_path.read_text())
agent_client = raw.get("agent_client") or {}
client = raw.get("client") or {}
host = str(agent_client.get("host") or client.get("host") or "127.0.0.1").strip() or "127.0.0.1"
if host in {"0.0.0.0", "::", "[::]"}:
    host = "127.0.0.1"
port = int(agent_client.get("port") or client.get("port") or 9131)
print(f"http://{host}:{port}/health")
PY
}

sprawl_agent_client_listen_port() {
  CONFIG_PATH="$SPRAWL_AGENT_CLIENT_CONFIG_PATH" "$SPRAWL_AGENT_CLIENT_PYTHON_BIN" - <<'PY'
import os
import tomllib
from pathlib import Path

config_path = Path(os.environ["CONFIG_PATH"]).expanduser()
raw = tomllib.loads(config_path.read_text())
agent_client = raw.get("agent_client") or {}
client = raw.get("client") or {}
port = int(agent_client.get("port") or client.get("port") or 9131)
print(port)
PY
}

sprawl_agent_client_pids() {
  local port
  port="$(sprawl_agent_client_listen_port)"

  if command -v lsof >/dev/null 2>&1; then
    lsof -tiTCP:"$port" -sTCP:LISTEN 2>/dev/null || true
    return
  fi

  if command -v ss >/dev/null 2>&1; then
    ss -ltnp "sport = :$port" 2>/dev/null \
      | awk -F 'pid=' 'NF > 1 {split($2, a, /[,)]/); print a[1]}' \
      | sort -u
    return
  fi

  pgrep -u "$(id -u)" -f '(^|[ /])sprawl_agent_client_server\.py([[:space:]]|$)' || true
}
