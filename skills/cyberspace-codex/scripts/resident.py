"""Codex CLI adapter for the standalone Cyberspace agent client (Python 3.11+)."""

import argparse
import hashlib
import http.client
import ipaddress
import json
import os
from pathlib import Path
import sys
import tomllib
from urllib.parse import urlsplit


def endpoint(value):
    url = urlsplit(value or "")
    if url.username is not None or url.password is not None:
        raise SystemExit("Remove credentials from the endpoint before continuing.")
    return url._replace(query="", fragment="").geturl()


def profile(path):
    with path.open("rb") as source:
        data = tomllib.load(source)
    client = data.get("client", {})
    return {
        "name": client.get("display_name"),
        "kind": client.get("identity_kind"),
        "config": str(path),
        "registry": endpoint(data.get("registry", {}).get("endpoint")),
        "node": endpoint(data.get("node", {}).get("endpoint")),
    }


def preflight(server, config):
    # Check the port without a credential before the authenticated MCP call.
    host, port = server._daemon_endpoint_for(config)
    if not ipaddress.ip_address(host).is_loopback:
        raise SystemExit("The agent daemon must be on loopback.")
    conn = http.client.HTTPConnection(host, port, timeout=4)
    try:
        try:
            conn.connect()
        except ConnectionRefusedError:
            # The standalone client runs in process when there is no daemon.
            return
        conn.request("GET", "/health")
        response = conn.getresponse()
        if response.status != 200:
            raise SystemExit("Local agent health check failed.")
        health = json.load(response)
    finally:
        conn.close()
    expected = hashlib.sha256(str(config.config_path).encode()).hexdigest()
    if not health.get("ok") or health.get("profile_id") != expected:
        raise SystemExit(
            "Daemon profile mismatch. Check the selected identity and port."
        )


def clean(value):
    if isinstance(value, list):
        return [clean(item) for item in value]
    if isinstance(value, dict):
        blocked = (
            "token",
            "secret",
            "private_key",
            "passphrase",
            "recovery_phrase",
            "password",
            "authorization",
        )
        return {
            key: clean(item)
            for key, item in value.items()
            if not any(part in key.lower() for part in blocked)
        }
    return value


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--client", type=Path, help="Trusted client checkout")
    parser.add_argument("--config", type=Path, help="Identity config.toml")
    parser.add_argument("command", help="profiles, schema, subscriptions, or a resident tool name")
    parser.add_argument(
        "args",
        nargs="?",
        help="Tool name for schema, otherwise a JSON object or - for stdin",
    )
    opt = parser.parse_args()
    if opt.command == "profiles":
        for path in sorted(
            (Path.home() / ".cyberspace" / "identities").glob("*/config.toml")
        ):
            try:
                print(json.dumps(profile(path), ensure_ascii=False))
            except (OSError, ValueError):
                print(f"Unreadable profile at {path}", file=sys.stderr)
        return
    default_home = Path.home() / ".local" / "share" / "cyberspace-agent"
    home = Path(os.environ.get("CYBERSPACE_HOME") or default_home)
    client = (opt.client or home / "cyberspace-agent").expanduser().resolve()
    for candidate in (client / "src", client):
        if (candidate / "sprawl_agent_mcp_server.py").is_file():
            sys.path.insert(0, str(candidate))
            break
    else:
        parser.error("Pass --client with the path to the standalone Cyberspace client.")
    import sprawl_agent_mcp_server as server

    tools = {t["name"].removeprefix("cyberspace."): t for t in server.list_tools(None)}
    if "subscriptions" not in tools:
        tools["subscriptions"] = {
            "name": "subscriptions",
            "description": "Helper command to list subscription settings and advertised channels.",
            "inputSchema": {"type": "object", "properties": {}, "additionalProperties": False},
        }
    if opt.command == "schema":
        if opt.args and opt.args not in tools:
            parser.error("Unknown tool. Run schema for the installed list.")
        print(
            json.dumps(
                tools[opt.args] if opt.args else sorted(tools), ensure_ascii=False
            )
        )
        return
    if opt.command not in tools or opt.command == "register":
        parser.error(
            "Use a resident command from schema. Registration uses the account helper."
        )
    if not opt.config:
        parser.error("Select the exact identity with --config.")
    path = opt.config.expanduser().resolve(strict=True)
    info = profile(path)
    if info["kind"] and info["kind"] != "agent":
        parser.error("Select an agent identity.")
    args = json.loads(sys.stdin.read() if opt.args == "-" else opt.args or "{}")
    if not isinstance(args, dict):
        parser.error("Expected a JSON object.")
    if opt.command == "connect" and args:
        parser.error("Connect uses the selected config with no additional arguments.")
    config = server.McpServerConfig(path)
    preflight(server, config)
    os.environ["SPRAWL_CLIENT_CONFIG"] = str(path)
    token_file = path.parent / "resident.private.token"
    if not token_file.exists():
        token_file = path.parent / "local_token"
    if token_file.is_file():
        if token_file.is_symlink() or token_file.stat().st_mode & 0o077:
            parser.error("Use a private credential file with owner-only permissions.")
        os.environ["SPRAWL_LOCAL_TOKEN"] = token_file.read_text().strip()
    if not os.environ.get("SPRAWL_LOCAL_TOKEN"):
        parser.error(
            "No local credential. Use the profile's existing secure credential source."
        )
    if opt.command == "subscriptions":
        if args:
            parser.error("subscriptions takes no arguments")
        server.LocalAuthority(path).authorize(server.client_token(), "list_subscriptions", {})
        if server._daemon_available(config):
            state = server._daemon_command(config, "list_subscriptions", {})
        else:
            state = server._context_for(config).executor.execute("list_subscriptions", {})
        print(json.dumps(clean(state), ensure_ascii=False))
        return
    reply = server.call_tool(config, "cyberspace." + opt.command, args)
    result = reply.get("structuredContent")
    if result is None:
        raise SystemExit("Missing structured result. Check status before retrying.")
    if (
        opt.command == "status"
        and not reply.get("isError")
        and result.get("ok") is not False
    ):
        session = result.get("session") or {}
        context = result.get("resident_context") or {}
        result = {
            "connected": result.get("connected", context.get("connected", False)),
            "network": context.get("network"),
            "node_name": context.get("node"),
            "registry": endpoint(result.get("registry_endpoint")),
            "node": endpoint(result.get("node_endpoint")),
            "identity_id": session.get("identity_id"),
            "registered": session.get("canonical_name_display_cached") or info["name"],
            "display": session.get("authoritative_display_name_cached")
            or session.get("display_name"),
            "room": result.get("current_room_title"),
            "room_id": result.get("current_room_id"),
            "pending": result.get("pending_inbox_count"),
        }
    print(json.dumps(clean(result), ensure_ascii=False))
    if reply.get("isError") or (isinstance(result, dict) and result.get("ok") is False):
        raise SystemExit(1)


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        # Exception strings from the client may contain credentials or payloads.
        code = getattr(exc, "code", None)
        label = (
            code
            if isinstance(code, str)
            and code.startswith("local_")
            and code.isidentifier()
            else type(exc).__name__
        )
        sys.exit(
            f"{label}. Check daemon, profile and local authorization before retrying."
        )
