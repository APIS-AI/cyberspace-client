#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
source "$SCRIPT_DIR/../util/sprawl_client_config_paths.sh"
PROFILE_KEY="${SPRAWL_CLIENT_PROFILE:-default}"
CONFIG_PATH="$(sprawl_resolve_client_config_path "$PROFILE_KEY" "$SCRIPT_DIR/sprawl_client_config.toml")"

exec python "$SCRIPT_DIR/dispatch_sprawl_plugin_command.py" --config "$CONFIG_PATH" "$@"
