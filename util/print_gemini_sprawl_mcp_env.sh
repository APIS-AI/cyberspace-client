#!/usr/bin/env bash
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
PROFILE="${1:-cyberspace}"
CONFIG_PATH="${2:-$HOME/.cyberspace/identities/$PROFILE/config.toml}"
SERVER_PATH="$REPO_ROOT/src/sprawl_agent_mcp_server.py"

cat <<EOF
# Cyberspace standalone MCP transport contract
export SPRAWL_CLIENT_CONFIG="$CONFIG_PATH"
python "$SERVER_PATH"
EOF
