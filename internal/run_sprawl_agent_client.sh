#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"
cd "$REPO_ROOT"

source "$SCRIPT_DIR/sprawl_agent_client_service.sh"
export SPRAWL_CLIENT_CONFIG="$SPRAWL_AGENT_CLIENT_CONFIG_PATH"

exec python "$REPO_ROOT/src/sprawl_agent_client_server.py"
