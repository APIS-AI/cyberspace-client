from __future__ import annotations

from sprawl_local_auth import LocalAuthority, client_token

import argparse
import json
import os
import time
import uuid
from pathlib import Path
from typing import Any

from sprawl_light_client_bootstrap import ensure_home, load_config, resolve_paths

SCRIPT_DIR = Path(__file__).resolve().parent
REPO_ROOT = SCRIPT_DIR.parent
DEFAULT_CONFIG_PATH = REPO_ROOT / "sprawl_client_config.example.toml"


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Send a command to a running Sprawl agent daemon.")
    parser.add_argument("--config", default=str(DEFAULT_CONFIG_PATH), help="Path to light client config.")
    parser.add_argument("--timeout", type=float, default=10.0, help="Seconds to wait for the matching response.")
    parser.add_argument("--no-wait", action="store_true", help="Send the command without waiting for a response.")
    parser.add_argument("--json", default=None, help="Raw JSON command payload.")
    parser.add_argument("command", nargs="*", help="Command and arguments.")
    return parser.parse_args(argv)


def _control_fifo_path(client_home: Path) -> Path:
    return client_home / "ipc" / "agent_control.fifo"


def _control_meta_path(client_home: Path) -> Path:
    return client_home / "ipc" / "agent_control.json"


def _events_log_path(logs_dir: Path) -> Path:
    return logs_dir / "sprawl_agent_daemon.jsonl"


def _resolve_config_path(config_path: str | Path) -> Path:
    path = Path(config_path).expanduser()
    if path.is_absolute():
        return path.resolve()
    if path.exists():
        return path.resolve()
    parts = path.parts
    if len(parts) >= 3 and parts[:3] == ("projects", "cyberspace", "client"):
        return (REPO_ROOT / Path(*parts[3:])).resolve()
    return (REPO_ROOT / path).resolve()


def _build_payload(args: argparse.Namespace) -> dict[str, Any]:
    if args.json:
        payload = json.loads(args.json)
        if not isinstance(payload, dict):
            raise RuntimeError("json_payload_must_be_object")
        return payload
    parts = list(args.command or [])
    if not parts:
        raise RuntimeError("command_required")
    command = str(parts[0]).strip().lower()
    payload: dict[str, Any] = {"command": command}
    rest = parts[1:]
    if command in {"status", "where", "look", "sync", "go_home", "set_home_here", "stop", "quit", "exit"}:
        return payload
    if command in {"say", "join"}:
        if not rest:
            raise RuntimeError(f"{command}_argument_required")
        key = "body" if command == "say" else "room"
        payload[key] = " ".join(rest)
        return payload
    if command in {"goto_object", "goto_participant"}:
        if not rest:
            raise RuntimeError(f"{command}_target_required")
        key = "object_id" if command == "goto_object" else "participant_id"
        payload[key] = rest[0]
        if len(rest) > 1:
            payload["movement_mode"] = rest[1]
        return payload
    if command in {"goto", "preview"}:
        if len(rest) not in {3, 4}:
            raise RuntimeError(f"{command}_requires_xyz")
        payload["x"] = float(rest[0])
        payload["y"] = float(rest[1])
        payload["z"] = float(rest[2])
        if len(rest) == 4:
            payload["movement_mode"] = rest[3]
        return payload
    if command == "heartbeat":
        if not rest:
            raise RuntimeError("heartbeat_seconds_required")
        payload["seconds"] = float(rest[0])
        return payload
    raise RuntimeError(f"unknown_command:{command}")


def _wait_for_response(events_log: Path, *, request_id: str, timeout: float) -> dict[str, Any]:
    deadline = time.monotonic() + max(0.1, timeout)
    events_log.parent.mkdir(parents=True, exist_ok=True)
    with events_log.open("a+", encoding="utf-8") as handle:
        handle.seek(0, os.SEEK_END)
        while time.monotonic() < deadline:
            line = handle.readline()
            if not line:
                time.sleep(0.1)
                continue
            try:
                payload = json.loads(line)
            except json.JSONDecodeError:
                continue
            if str(payload.get("request_id") or "") != request_id:
                continue
            return payload
    raise RuntimeError(f"response_timeout:{request_id}")


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    config_path = _resolve_config_path(args.config)
    config = load_config(config_path)
    paths = resolve_paths(config, config_path=config_path)
    ensure_home(paths)
    fifo_path = _control_fifo_path(paths.client_home)
    meta_path = _control_meta_path(paths.client_home)
    events_log = _events_log_path(paths.logs_dir)
    if not fifo_path.exists():
        raise SystemExit(json.dumps({"ok": False, "error": f"daemon_not_running:{fifo_path}"}, ensure_ascii=True))
    payload = _build_payload(args)
    request_id = str(payload.get("request_id") or uuid.uuid4())
    payload["request_id"] = request_id
    token = client_token()
    LocalAuthority(config_path).authorize(token, payload.get("command"), payload)
    payload["local_token"] = token
    try:
        fd = os.open(fifo_path, os.O_WRONLY | os.O_NONBLOCK)
    except OSError as exc:
        raise SystemExit(json.dumps({"ok": False, "error": f"daemon_not_available:{exc}"}, ensure_ascii=True)) from exc
    try:
        os.write(fd, (json.dumps(payload, ensure_ascii=True) + "\n").encode("utf-8"))
    finally:
        os.close(fd)
    if args.no_wait:
        result = {
            "ok": True,
            "request_id": request_id,
            "sent": {key: value for key, value in payload.items() if key != "local_token"},
            "control_meta": str(meta_path),
            "events_log": str(events_log),
        }
        print(json.dumps(result, ensure_ascii=True))
        return 0
    response = _wait_for_response(events_log, request_id=request_id, timeout=args.timeout)
    print(json.dumps(response, ensure_ascii=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
