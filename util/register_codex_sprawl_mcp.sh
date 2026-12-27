#!/usr/bin/env bash
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
NAME="${1:-cyberspace}"
PROFILE="${2:-cyberspace}"
CONFIG_PATH="${3:-$HOME/.cyberspace/identities/$PROFILE/config.toml}"

codex mcp remove "$NAME" >/dev/null 2>&1 || true
codex mcp add "$NAME" \
  --env "SPRAWL_CLIENT_CONFIG=$CONFIG_PATH" \
  -- python "$REPO_ROOT/src/sprawl_agent_mcp_server.py"

echo "Registered Codex MCP server '$NAME' -> $CONFIG_PATH"
