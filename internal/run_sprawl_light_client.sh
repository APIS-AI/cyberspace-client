#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"
cd "$REPO_ROOT"
source "$REPO_ROOT/util/sprawl_client_config_paths.sh"

export SPRAWL_LIGHT_CLIENT_PROFILE="${SPRAWL_LIGHT_CLIENT_PROFILE:-human}"
export SPRAWL_CLIENT_CONFIG="$(sprawl_resolve_client_config_path \
  "$SPRAWL_LIGHT_CLIENT_PROFILE" \
  "$REPO_ROOT/sprawl_client_config_${SPRAWL_LIGHT_CLIENT_PROFILE}.toml" \
  "$REPO_ROOT/sprawl_client_config_human.toml" \
  "$REPO_ROOT/sprawl_client_config.example.toml")"

source "$SCRIPT_DIR/sprawl_light_client_service.sh"
exec "$SPRAWL_LIGHT_CLIENT_PYTHON_BIN" "$REPO_ROOT/src/sprawl_light_client_server.py"
