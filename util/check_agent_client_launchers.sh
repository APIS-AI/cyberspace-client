#!/usr/bin/env bash
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
SERVER_SCRIPT="$REPO_ROOT/src/sprawl_agent_client_server.py"
LAUNCHERS=(
  "$REPO_ROOT/internal/sprawl_agent_client_service.sh"
  "$REPO_ROOT/internal/start_sprawl_agent_client.sh"
  "$REPO_ROOT/internal/run_sprawl_agent_client.sh"
  "$REPO_ROOT/agent_client/start.sh"
  "$REPO_ROOT/agent_client/run.sh"
  "$REPO_ROOT/agent_client/status.sh"
  "$REPO_ROOT/agent_client/stop.sh"
)

require_cmd() {
  local cmd="$1"
  command -v "$cmd" >/dev/null 2>&1 || {
    echo "missing required command: $cmd" >&2
    exit 1
  }
}

assert_no_bad_server_refs() {
  local matches
  matches="$({
    rg -n 'internal/sprawl_agent_client_server\.py' "$REPO_ROOT/internal" "$REPO_ROOT/agent_client" || true
    rg -n '\$SCRIPT_DIR/sprawl_agent_client_server\.py' "$REPO_ROOT/internal" "$REPO_ROOT/agent_client" || true
    rg -n '\$SPRAWL_AGENT_CLIENT_SCRIPT_DIR/sprawl_agent_client_server\.py' "$REPO_ROOT/internal" "$REPO_ROOT/agent_client" || true
  } | sed '/^$/d')"
  if [[ -n "$matches" ]]; then
    echo "unexpected internal server-path references found:" >&2
    echo "$matches" >&2
    exit 1
  fi
}

run_static_checks() {
  [[ -f "$SERVER_SCRIPT" ]] || {
    echo "missing server script: $SERVER_SCRIPT" >&2
    exit 1
  }

  bash -n "${LAUNCHERS[@]}"
  assert_no_bad_server_refs
  python -m py_compile "$SERVER_SCRIPT"
  echo "static checks passed"
}

find_free_port() {
  python - <<'PY'
import socket
with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
    s.bind(("127.0.0.1", 0))
    print(s.getsockname()[1])
PY
}

make_temp_config() {
  local tmpdir="$1"
  local port="$2"
  python - "$REPO_ROOT/examples/agent_client/agent.example.toml" "$tmpdir/config.toml" "$tmpdir" "$port" <<'PY'
from pathlib import Path
import sys

src = Path(sys.argv[1])
out = Path(sys.argv[2])
client_home = sys.argv[3]
port = sys.argv[4]
text = src.read_text()
text = text.replace('port = 9132', f'port = {port}', 1)
text = text.replace('client_home = "."', f'client_home = "{client_home}"', 1)
out.write_text(text)
PY
}

run_live_check() {
  require_cmd curl
  require_cmd systemctl

  local tmpdir
  tmpdir="$(mktemp -d)"
  local port
  port="$(find_free_port)"
  local config="$tmpdir/config.toml"

  make_temp_config "$tmpdir" "$port"

  echo "live check port=$port"
  SPRAWL_CLIENT_CONFIG="$config" bash "$REPO_ROOT/agent_client/start.sh"
  curl -fsS "http://127.0.0.1:${port}/health" >/dev/null
  SPRAWL_CLIENT_CONFIG="$config" bash "$REPO_ROOT/agent_client/status.sh" >/dev/null
  SPRAWL_CLIENT_CONFIG="$config" bash "$REPO_ROOT/agent_client/stop.sh" >/dev/null
  rm -rf "$tmpdir"
  echo "live checks passed"
}

main() {
  run_static_checks
  if [[ "${1:-}" == "--live" ]]; then
    run_live_check
  fi
}

main "$@"
