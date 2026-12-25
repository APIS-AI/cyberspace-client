#!/usr/bin/env bash
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
source "$REPO_ROOT/util/sprawl_client_config_paths.sh"
export SPRAWL_LIGHT_CLIENT_PROFILE="${SPRAWL_LIGHT_CLIENT_PROFILE:-human}"
export SPRAWL_CLIENT_CONFIG="$(sprawl_resolve_client_config_path \
  "$SPRAWL_LIGHT_CLIENT_PROFILE" \
  "$REPO_ROOT/sprawl_client_config_human.toml" \
  "$REPO_ROOT/sprawl_client_config.example.toml")"
exec bash "$REPO_ROOT/internal/status_sprawl_light_client.sh" "$@"
