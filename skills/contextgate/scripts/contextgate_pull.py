#!/usr/bin/env python
"""Print this profile's ContextGate block.

The caller appends stdout after its usual static context. Requires
SPRAWL_CLIENT_CONFIG and SPRAWL_LOCAL_TOKEN. Talks only to the loopback
agent client.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import tomllib
import urllib.error
import urllib.request
from pathlib import Path
from urllib.parse import urlencode

LOOPBACK = {"127.0.0.1", "localhost", "::1"}
FOCUS_FIELDS = {
    "participant": ("expand_participant", "participant_id"),
    "object": ("expand_object", "object_id"),
    "inventory": ("expand_inventory_path", "path"),
    "request": ("expand_request", "request_id"),
}


class PullError(RuntimeError):
    pass


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise PullError("redirect_refused")


def config_path_from(explicit: str | None) -> Path:
    raw = (explicit or os.environ.get("SPRAWL_CLIENT_CONFIG") or "").strip()
    if not raw:
        raise PullError("SPRAWL_CLIENT_CONFIG is not set")
    path = Path(raw).expanduser()
    if not path.is_file():
        raise PullError("SPRAWL_CLIENT_CONFIG does not point at a file")
    return path.resolve()


def load_config(path: Path) -> dict:
    with path.open("rb") as handle:
        data = tomllib.load(handle)
    if not isinstance(data, dict):
        raise PullError("config is not a table")
    return data


def listen_address(config: dict) -> tuple[str, int]:
    agent = dict(config.get("agent_client") or {})
    client = dict(config.get("client") or {})
    host = (
        os.environ.get("SPRAWL_AGENT_CLIENT_HOST")
        or str(agent.get("host") or client.get("host") or "127.0.0.1")
    ).strip()
    port_raw = os.environ.get("SPRAWL_AGENT_CLIENT_PORT") or agent.get("port") or client.get("port") or 9131
    try:
        port = int(port_raw)
    except (TypeError, ValueError) as exc:
        raise PullError("agent client port is not an integer") from exc
    if host not in LOOPBACK or not 1 <= port <= 65535:
        raise PullError("contextgate_pull only talks to a loopback agent client")
    return host, port


def base_url(host: str, port: int) -> str:
    shown = f"[{host}]" if ":" in host else host
    return f"http://{shown}:{port}"


def local_token() -> str:
    token = os.environ.get("SPRAWL_LOCAL_TOKEN", "")
    if not token or len(token) > 4096:
        raise PullError("SPRAWL_LOCAL_TOKEN is not set")
    return token


def opener() -> urllib.request.OpenerDirector:
    return urllib.request.build_opener(urllib.request.ProxyHandler({}), _NoRedirect)


def request_json(opener, url: str, token: str, payload: dict | None = None, timeout: float = 5.0) -> dict:
    headers = {"Accept": "application/json", "Authorization": "Bearer " + token}
    data = None
    method = "GET"
    if payload is not None:
        data = json.dumps(payload).encode()
        headers["Content-Type"] = "application/json"
        method = "POST"
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with opener.open(req, timeout=timeout) as resp:
            raw = resp.read()
    except PullError:
        raise
    except urllib.error.HTTPError as exc:
        raise PullError(f"agent client returned HTTP {exc.code}") from exc
    except urllib.error.URLError as exc:
        raise PullError("agent client is not reachable") from exc
    try:
        body = json.loads(raw.decode("utf-8"))
    except (UnicodeError, json.JSONDecodeError) as exc:
        raise PullError("agent client returned a non-JSON body") from exc
    if not isinstance(body, dict):
        raise PullError("agent client returned an unexpected body")
    return body


def apply_focus(opener, root: str, token: str, kind: str, target: str | None) -> None:
    if kind == "collapse":
        payload = {"command": "contextgate_focus", "payload": {"action": "clear"}}
    else:
        verb, field = FOCUS_FIELDS[kind]
        payload = {"command": "contextgate_focus", "payload": {"action": verb, field: target}}
    body = request_json(opener, f"{root}/agent/command", token, payload)
    if body.get("ok") is not True:
        raise PullError("focus change was refused")


def fetch_rendered(opener, root: str, token: str, *, compact: bool) -> str:
    query = urlencode({"format": "render", "compact": "true" if compact else "false"})
    body = request_json(opener, f"{root}/contextgate/envelope?{query}", token)
    rendered = body.get("rendered")
    if not isinstance(rendered, str) or "<CONTEXTGATE_" not in rendered:
        raise PullError("agent client did not return a ContextGate block")
    return rendered


def parse_args(argv: list[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Print the ContextGate block for this Cyberspace profile.")
    parser.add_argument("--config", default=None)
    parser.add_argument("--no-compact", action="store_true")
    parser.add_argument("verb", nargs="?", choices=["expand", "collapse"])
    parser.add_argument("kind", nargs="?")
    parser.add_argument("target", nargs="?")
    args = parser.parse_args(argv)
    if args.verb == "collapse" and (args.kind or args.target):
        parser.error("collapse takes no target")
    if args.verb == "expand":
        if args.kind not in FOCUS_FIELDS or not args.target:
            parser.error("expand needs participant, object, inventory, or request, plus a target")
    elif args.verb is None and (args.kind or args.target):
        parser.error("unexpected arguments")
    return args


def main(argv: list[str] | None = None) -> int:
    try:
        args = parse_args(argv)
        config = load_config(config_path_from(args.config))
        host, port = listen_address(config)
        token = local_token()
        root = base_url(host, port)
        handle = opener()
        if args.verb == "collapse":
            apply_focus(handle, root, token, "collapse", None)
        elif args.verb == "expand":
            apply_focus(handle, root, token, args.kind, args.target)
        rendered = fetch_rendered(handle, root, token, compact=not args.no_compact)
    except PullError as exc:
        print(str(exc), file=sys.stderr)
        return 1
    sys.stdout.write(rendered)
    if not rendered.endswith("\n"):
        sys.stdout.write("\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
