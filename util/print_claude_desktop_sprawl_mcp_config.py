#!/usr/bin/env python
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path


def default_config_path(profile: str) -> str:
    return os.path.join(os.path.expanduser("~"), ".cyberspace", "identities", profile, "config.toml")


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Print a Claude-style mcpServers config block for the standalone Cyberspace MCP server."
    )
    parser.add_argument("--name", default="cyberspace", help="MCP server name to emit")
    parser.add_argument("--profile", default="cyberspace", help="Cyberspace profile name")
    parser.add_argument("--config-path", help="Explicit Cyberspace config path")
    args = parser.parse_args()

    repo_root = Path(__file__).resolve().parents[1]
    server_path = repo_root / "src" / "sprawl_agent_mcp_server.py"
    config_path = args.config_path or default_config_path(args.profile)

    snippet = {
        "mcpServers": {
            args.name: {
                "command": "python",
                "args": [str(server_path)],
                "env": {
                    "SPRAWL_CLIENT_CONFIG": config_path,
                },
            }
        }
    }
    print(json.dumps(snippet, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
