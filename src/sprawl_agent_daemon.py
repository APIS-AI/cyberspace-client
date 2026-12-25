from __future__ import annotations

from sprawl_local_auth import LocalAuthority, LocalAuthError

import argparse
import fcntl
import json
import os
import select
import sys
import time
from pathlib import Path
from typing import Any

SCRIPT_DIR = Path(__file__).resolve().parent
REPO_ROOT = SCRIPT_DIR.parent
for _module_dir in (REPO_ROOT, SCRIPT_DIR):
    if str(_module_dir) not in sys.path:
        sys.path.insert(0, str(_module_dir))

from sprawl_agent_command_executor import ResidentPathError, SprawlAgentCommandExecutor
from sprawl_light_client_runtime import SprawlLightClientRuntime, _participant_id_for_identity

DEFAULT_CONFIG_PATH = REPO_ROOT / "sprawl_client_config.example.toml"
DEFAULT_ROOM_REF = "Public"
DEFAULT_HEARTBEAT_SECONDS = 2.5
# Cloudflare drops an idle websocket at about 100 seconds. The heartbeat keeps the
# socket warm, so the ceiling stays well under that even if a deployment configures
# a slower cadence. The floor keeps a tight loop from spinning.
MIN_HEARTBEAT_SECONDS = 0.1
MAX_HEARTBEAT_SECONDS = 60.0


def bounded_heartbeat_seconds(value: float) -> float:
    return min(MAX_HEARTBEAT_SECONDS, max(MIN_HEARTBEAT_SECONDS, float(value)))
DEFAULT_EVENT_KINDS = (
    "room_message",
    "direct_message",
    "room_presence",
    "request",
    "identity_presentation",
    "object_fault",
    "object_reconciliation",
)
EMIT_LOG_HANDLE = None
RECOVERABLE_SESSION_ERRORS = {
    "expired_login",
    "session_token_mismatch",
    "login_not_found",
    "authentication_required",
    "participant_not_connected",
}
DEFAULT_COWORK_LIMITS = {
    "request_limit": 5,
    "room_message_limit": 5,
    "direct_message_limit": 5,
    "participant_limit": 8,
}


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


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Background JSON-lines agent client for Cyberspace.")
    parser.add_argument("--config", default=str(DEFAULT_CONFIG_PATH), help="Path to light client config.")
    parser.add_argument("--name", default=None, help="Display name override.")
    parser.add_argument("--identity-kind", default=None, help="Identity kind override.")
    parser.add_argument("--node-endpoint", default=None, help="Node endpoint override.")
    parser.add_argument("--room-id", default=DEFAULT_ROOM_REF, help="Room UUID or room title. Defaults to Public.")
    parser.add_argument(
        "--heartbeat-seconds",
        type=float,
        default=DEFAULT_HEARTBEAT_SECONDS,
        help="Polling cadence for syncing room state and emitting updates.",
    )
    parser.add_argument(
        "--history-limit",
        type=int,
        default=20,
        help="How many cached room messages to emit on startup.",
    )
    return parser.parse_args(argv)


def _emit(payload: dict[str, Any]) -> None:
    line = json.dumps(payload, ensure_ascii=True)
    sys.stdout.write(line + "\n")
    sys.stdout.flush()
    if EMIT_LOG_HANDLE is not None:
        EMIT_LOG_HANDLE.write(line + "\n")
        EMIT_LOG_HANDLE.flush()


def _set_emit_log_handle(handle) -> None:
    global EMIT_LOG_HANDLE
    EMIT_LOG_HANDLE = handle


def _error_payload(message: str, *, command: str | None = None, request_id: str | None = None) -> dict[str, Any]:
    payload: dict[str, Any] = {"type": "error", "ok": False, "error": message}
    if command:
        payload["command"] = command
    if request_id:
        payload["request_id"] = request_id
    return payload


def _display_room_title(title: str | None, room_id: str | None = None) -> str:
    normalized = str(title or "").strip()
    if normalized == "Main":
        return "Public"
    return normalized or str(room_id or "unknown")


def _format_position_tuple(position: dict[str, Any] | None) -> tuple[float, float, float] | None:
    if not isinstance(position, dict):
        return None
    return (
        float(position.get("x") or 0.0),
        float(position.get("y") or 0.0),
        float(position.get("z") or 0.0),
    )


def _is_uuid_like(value: str) -> bool:
    import uuid

    try:
        uuid.UUID(str(value))
    except (ValueError, TypeError):
        return False
    return True


def _resolve_room(runtime: SprawlLightClientRuntime, room_ref: str) -> dict[str, Any]:
    runtime.refresh_rooms()
    room_key = str(room_ref or "").strip()
    if not room_key:
        raise RuntimeError("room_ref_required")
    for room in runtime.list_rooms():
        room_id = str(room.get("room_id") or "")
        title = str(room.get("title") or "")
        if room_key == room_id or room_key.lower() == title.lower():
            return dict(room)
    if _is_uuid_like(room_key):
        return {"room_id": room_key, "title": room_key}
    raise RuntimeError(f"room_not_found:{room_ref}")


def _ensure_connected(
    runtime: SprawlLightClientRuntime,
    *,
    name: str | None,
    identity_kind: str | None,
    node_endpoint: str | None,
) -> dict[str, Any]:
    requested_name = name or runtime.config.display_name
    try:
        status = runtime.get_status()
    except RuntimeError as exc:
        if str(exc) not in RECOVERABLE_SESSION_ERRORS:
            raise
        status = {"connected": False, "session": None}
    session = dict(status.get("session") or {})
    if status.get("connected"):
        active_name = str(session.get("display_name") or "")
        identity_id = str(session.get("identity_id") or "")
        participant_id = str(session.get("participant_id") or "")
        if identity_id and participant_id != _participant_id_for_identity(identity_id):
            return runtime.connect(
                display_name=name,
                identity_kind=identity_kind,
                node_endpoint=node_endpoint,
            )
        if name is None or active_name == str(requested_name or ""):
            try:
                runtime.refresh_manifest()
                inspect_location = getattr(runtime, "inspect_current_location", None)
                if callable(inspect_location):
                    inspect_location()
                return runtime.get_status()
            except RuntimeError as exc:
                if str(exc) not in RECOVERABLE_SESSION_ERRORS:
                    raise
    return runtime.connect(
        display_name=name,
        identity_kind=identity_kind,
        node_endpoint=node_endpoint,
    )


def _acquire_client_lock(runtime: SprawlLightClientRuntime):
    lock_path = runtime.paths.client_home / "live_client.lock"
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    handle = lock_path.open("a+", encoding="utf-8")
    try:
        fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError as exc:
        handle.seek(0)
        owner = handle.read().strip() or "another live client process"
        handle.close()
        raise RuntimeError(
            f"client_lock_active:{lock_path}: {owner}. "
            "Only one live watcher may use this client profile at a time."
        ) from exc
    handle.seek(0)
    handle.truncate()
    handle.write(f"pid={os.getpid()} argv={' '.join(sys.argv)}\n")
    handle.flush()
    return handle


def _control_fifo_path(runtime: SprawlLightClientRuntime) -> Path:
    return runtime.paths.client_home / "ipc" / "agent_control.fifo"


def _control_meta_path(runtime: SprawlLightClientRuntime) -> Path:
    return runtime.paths.client_home / "ipc" / "agent_control.json"


def _events_log_path(runtime: SprawlLightClientRuntime) -> Path:
    return runtime.paths.logs_dir / "sprawl_agent_daemon.jsonl"


class SprawlAgentDaemon:
    def __init__(
        self,
        runtime: SprawlLightClientRuntime,
        *,
        heartbeat_seconds: float,
        room_ref: str,
        history_limit: int,
    ) -> None:
        self.runtime = runtime
        self.local_authority = LocalAuthority(runtime.config_path)
        self.heartbeat_seconds = bounded_heartbeat_seconds(heartbeat_seconds)
        self.room_ref = room_ref
        self.history_limit = max(0, int(history_limit))
        self._stop = False
        self._last_room_id: str | None = None
        self._last_position: tuple[float, float, float] | None = None
        self._last_movement_snapshot: tuple[str, float] | None = None
        self._last_presence_snapshot: tuple[str, str, int] | None = None
        self._seen_signatures: dict[str, str] | None = None
        self._session: dict[str, Any] = {}
        self._control_fd: int | None = None
        self._control_buffer = ""
        self._tick_count = 0
        self._connect_kwargs: dict[str, Any] = {}
        self.command_executor = SprawlAgentCommandExecutor(
            runtime,
            status_provider=self._agent_status,
            subscription_provider=self._subscription_state,
        )

    def _trigger_policy(self) -> dict[str, Any]:
        monitored = sorted(
            str(item.get("feature_channel") or "")
            for item in self.runtime.list_subscriptions()
            if bool(item.get("enabled")) and str(item.get("mode") or "default") == "monitor"
        )
        return {
            "event_kinds": list(DEFAULT_EVENT_KINDS),
            "turn_opportunity": "on_change",
            "monitored_feature_channels": monitored,
            "action_required_when": {
                "room_events": True,
                "request_events": True,
                "identity_updates": True,
                "room_changed": True,
                "position_changed": self._positions_watched(),
                "movement_active": True,
            },
        }

    def _positions_watched(self) -> bool:
        """User movement wakes an agent only after that agent turns positions on."""
        for item in self.runtime.list_subscriptions():
            if str(item.get("feature_channel") or "") != "positions":
                continue
            return bool(item.get("enabled"))
        return False

    def _subscription_state(self) -> dict[str, Any]:
        subscriptions = list(self.runtime.list_subscriptions())
        enabled = sorted(
            str(item.get("feature_channel") or "")
            for item in subscriptions
            if bool(item.get("enabled"))
        )
        monitored = sorted(
            str(item.get("feature_channel") or "")
            for item in subscriptions
            if bool(item.get("enabled")) and str(item.get("mode") or "default") == "monitor"
        )
        return {
            "items": subscriptions,
            "enabled_feature_channels": enabled,
            "monitored_feature_channels": monitored,
            "trigger_policy": self._trigger_policy(),
        }

    def _agent_status(self) -> dict[str, Any]:
        status = dict(self.runtime.get_status())
        status["subscriptions"] = self._subscription_state()
        return status

    def _is_recoverable_session_error(self, exc: Exception) -> bool:
        return str(exc) in {"expired_login", "session_token_mismatch", "login_not_found", "authentication_required"}

    def _reconnect_session(self) -> dict[str, Any]:
        if not self._connect_kwargs:
            raise RuntimeError("session_reconnect_not_configured")
        connected = self.connect(**self._connect_kwargs)
        room = dict(connected.get("room") or {})
        self._write_control_meta({"room_id": str(room.get("room_id") or self._last_room_id or "")})
        _emit(
            {
                "type": "reconnected",
                "ok": True,
                "session": self._session,
                "room": room,
            }
        )
        return connected

    def _run_with_session_recovery(self, fn):
        try:
            return fn()
        except RuntimeError as exc:
            if not self._is_recoverable_session_error(exc):
                raise
            self._reconnect_session()
            return fn()

    def _presence_ready(self) -> bool:
        try:
            status = self.runtime.get_status()
        except Exception:
            return False
        presence = dict(status.get("presence_validation") or {})
        return not bool(presence.get("event_delivery_blocked")) and str(presence.get("status") or "") == "ok"

    def _run_presence_gated(self, fn, *, timeout_seconds: float | None = None):
        deadline = time.monotonic() + max(1.0, float(timeout_seconds or max(self.heartbeat_seconds * 2.5, 3.0)))
        last_exc: Exception | None = None
        while time.monotonic() < deadline:
            try:
                return fn()
            except RuntimeError as exc:
                if str(exc) not in {"node_presence_not_confirmed", "presence_validation_failed"}:
                    raise
                last_exc = exc
                time.sleep(min(0.5, self.heartbeat_seconds))
                continue
        if last_exc is not None:
            raise last_exc
        return fn()

    def connect(self, *, name: str | None, identity_kind: str | None, node_endpoint: str | None) -> dict[str, Any]:
        self._connect_kwargs = {
            "name": name,
            "identity_kind": identity_kind,
            "node_endpoint": node_endpoint,
        }
        status = _ensure_connected(
            self.runtime,
            name=name,
            identity_kind=identity_kind,
            node_endpoint=node_endpoint,
        )
        self._session = dict(status.get("session") or {})
        from sprawl_agent_client_api import apply_subscription_defaults_once

        apply_subscription_defaults_once(self.runtime)
        self._write_control_meta({})
        return {"status": status, "room": None}

    def setup_ipc(self) -> None:
        fifo_path = _control_fifo_path(self.runtime)
        fifo_path.parent.mkdir(parents=True, exist_ok=True)
        if fifo_path.exists() and not fifo_path.is_fifo():
            raise RuntimeError(f"control_fifo_conflict:{fifo_path}")
        if not fifo_path.exists():
            os.mkfifo(fifo_path, 0o600)
        self._control_fd = os.open(fifo_path, os.O_RDWR | os.O_NONBLOCK)
        self._write_control_meta({})

    def close_ipc(self) -> None:
        if self._control_fd is not None:
            os.close(self._control_fd)
            self._control_fd = None

    def shutdown(self) -> None:
        """Stop the heartbeat loop and close this profile's database."""
        self._stop = True
        self.close_ipc()
        closer = getattr(self.runtime, "close", None)
        if callable(closer):
            closer()

    def _write_control_meta(self, extra: dict[str, Any]) -> None:
        meta_path = _control_meta_path(self.runtime)
        meta_path.parent.mkdir(parents=True, exist_ok=True)
        subscription_state = self._subscription_state()
        payload = {
            "pid": os.getpid(),
            "control_fifo": str(_control_fifo_path(self.runtime)),
            "events_log": str(_events_log_path(self.runtime)),
            "heartbeat_seconds": self.heartbeat_seconds,
            "room_id": self._last_room_id or "",
            "session_identity_id": str(self._session.get("identity_id") or ""),
            "session_display_name": str(self._session.get("display_name") or ""),
            "enabled_feature_channels": list(subscription_state.get("enabled_feature_channels") or []),
            "monitored_feature_channels": list(subscription_state.get("monitored_feature_channels") or []),
            "trigger_policy": subscription_state.get("trigger_policy") or {},
        }
        payload.update(extra)
        meta_path.write_text(json.dumps(payload, ensure_ascii=True, indent=2) + "\n", encoding="utf-8")

    def emit_hello(self, room: dict[str, Any] | None) -> None:
        room_payload = dict(room or {})
        room_id = str(room_payload.get("room_id") or "")
        self._write_control_meta({"room_id": room_id})
        _emit(
            {
                "type": "hello",
                "ok": True,
                "session": self._session,
                "room": room_payload or None,
                "heartbeat_seconds": self.heartbeat_seconds,
                "control_fifo": str(_control_fifo_path(self.runtime)),
                "events_log": str(_events_log_path(self.runtime)),
            }
        )
        if room_id:
            messages = self.runtime.list_room_messages(room_id, limit=max(0, self.history_limit))
            if self.history_limit > 0 and messages:
                _emit(
                    {
                        "type": "history",
                        "room_id": room_id,
                        "room_title": _display_room_title(room_payload.get("title"), room_id),
                        "items": messages,
                    }
                )
        self._emit_cowork_card(include_unchanged=True)

    def _remember_signatures(self, card: dict[str, Any]) -> None:
        root = card.get("root") if isinstance(card.get("root"), dict) else card
        signatures = root.get("signatures") if isinstance(root, dict) else None
        if isinstance(signatures, dict):
            self._seen_signatures = {str(key): str(value) for key, value in signatures.items()}

    def _emit_cowork_card(self, *, include_unchanged: bool) -> None:
        payload = dict(DEFAULT_COWORK_LIMITS)
        payload["include_unchanged"] = bool(include_unchanged)
        if self._last_room_id:
            payload["room_id"] = self._last_room_id
        if self._seen_signatures is not None and not include_unchanged:
            payload["seen"] = dict(self._seen_signatures)
        card = self.command_executor.execute("cowork_card", payload)
        self._remember_signatures(card)
        _emit(
            {
                "type": "cowork",
                "card": card,
            }
        )

    def _emit_presence_snapshot(self) -> None:
        try:
            presence = self.runtime.inspect_node_presence()
        except Exception as exc:
            _emit({"type": "presence_error", "error": str(exc)})
            return
        snapshot = (
            str(presence.get("presence_nonce") or ""),
            str(presence.get("presence_hash") or ""),
            int(presence.get("participant_count") or 0),
        )
        if snapshot == self._last_presence_snapshot:
            return
        self._last_presence_snapshot = snapshot
        _emit(
            {
                "type": "presence",
                "presence_nonce": presence.get("presence_nonce"),
                "presence_hash": presence.get("presence_hash"),
                "participant_count": int(presence.get("participant_count") or 0),
                "confidence_state": presence.get("confidence_state"),
                "other_visible_participant_count": int(presence.get("other_visible_participant_count") or 0),
                "other_witness_count": int(presence.get("other_witness_count") or 0),
            }
        )

    def heartbeat_once(self) -> None:
        self._run_with_session_recovery(self._heartbeat_once_impl)

    def _heartbeat_once_impl(self) -> None:
        self._tick_count += 1
        location = self.runtime.inspect_current_location()
        room_id = str(location.get("room_id") or "")
        room = dict(location.get("room") or {})
        room_title = _display_room_title(room.get("title"), room_id)
        collected_count = 0
        pending_remaining = 0
        request_count = 0
        request_pending_remaining = 0
        identity_update_count = 0
        identity_pending_remaining = 0
        room_changed = False
        if room_id and room_id != self._last_room_id:
            self._last_room_id = room_id
            room_changed = True
            _emit({"type": "room_changed", "room_id": room_id, "room_title": room_title})
        position = _format_position_tuple(dict(location.get("position") or {}))
        position_changed = False
        if position and position != self._last_position:
            self._last_position = position
            if self._positions_watched():
                position_changed = True
                _emit({"type": "position", "room_id": room_id, "position": {"x": position[0], "y": position[1], "z": position[2]}})
        if room_id:
            try:
                sync_result = self.runtime.sync_room(room_id)
                _emit({"type": "sync", "room_id": room_id, "result": sync_result})
            except RuntimeError as exc:
                _emit({"type": "sync_error", "room_id": room_id, "error": str(exc)})
            inbox = self.runtime.collect_all_inbox(room_id=room_id, event_kinds=list(DEFAULT_EVENT_KINDS))
            collected_count = len(list(inbox.get("items") or []))
            pending_remaining = int(inbox.get("pending_matching_remaining") or 0)
            for item in list(inbox.get("items") or []):
                _emit({"type": "event", "event": item})
        try:
            request_sync = self.runtime.sync_requests()
            if int(request_sync.get("requests") or 0):
                _emit({"type": "request_sync", "result": request_sync})
        except RuntimeError as exc:
            _emit({"type": "request_sync_error", "error": str(exc)})
        request_updates = self.runtime.collect_inbox(limit=50, event_kinds=["request"])
        request_count = len(list(request_updates.get("items") or []))
        request_pending_remaining = int(request_updates.get("pending_matching_remaining") or 0)
        for item in list(request_updates.get("items") or []):
            _emit({"type": "event", "event": item})
        identity_updates = self.runtime.collect_inbox(limit=50, event_kinds=["identity_presentation"])
        identity_update_count = len(list(identity_updates.get("items") or []))
        identity_pending_remaining = int(identity_updates.get("pending_matching_remaining") or 0)
        for item in list(identity_updates.get("items") or []):
            _emit({"type": "event", "event": item})
        movement = self.runtime.inspect_current_movement()
        if movement:
            snapshot = (
                str(movement.get("movement_id") or ""),
                round(float(movement.get("progress_ratio") or 0.0), 3),
            )
            if snapshot != self._last_movement_snapshot:
                self._last_movement_snapshot = snapshot
                _emit({"type": "movement", "movement": movement})
        elif self._last_movement_snapshot is not None:
            self._last_movement_snapshot = None
            _emit({"type": "movement", "movement": None})
        self._emit_presence_snapshot()
        action_required = bool(
            collected_count
            or request_count
            or identity_update_count
            or room_changed
            or position_changed
            or movement
        )
        _emit(
            {
                "type": "heartbeat",
                "tick": self._tick_count,
                "room_id": room_id,
                "room_title": room_title,
                "position": {"x": position[0], "y": position[1], "z": position[2]} if position else None,
                "movement_active": bool(movement),
                "collected_event_count": collected_count,
                "pending_room_event_count": pending_remaining,
                "request_event_count": request_count,
                "pending_request_event_count": request_pending_remaining,
                "identity_update_count": identity_update_count,
                "pending_identity_update_count": identity_pending_remaining,
                "turn_opportunity": action_required,
                "action_required": action_required,
            }
        )
        if action_required or self._tick_count == 1:
            self._emit_cowork_card(include_unchanged=False)

    def _command_result(self, command: str, request_id: str | None, result: Any) -> None:
        payload: dict[str, Any] = {"type": "command_result", "ok": True, "command": command, "result": result}
        if request_id:
            payload["request_id"] = request_id
        _emit(payload)

    def handle_command(self, raw_line: str) -> None:
        line = str(raw_line or "").strip()
        if not line:
            return
        command = ""
        request_id = None
        try:
            payload = json.loads(line)
            if not isinstance(payload, dict):
                raise LocalAuthError("local_invalid_request", 400)
            token = payload.pop("local_token", None)
            command = str(payload.get("command") or "").strip().lower()
            request_id = str(payload.get("request_id") or "").strip() or None
            self.local_authority.authorize(token, command, payload)
            self._run_with_session_recovery(lambda: self._handle_command(command=command, payload=payload, request_id=request_id))
        except ResidentPathError as exc:
            emitted = {
                "type": "command_result",
                "ok": False,
                "command": command,
                **exc.envelope(),
            }
            if request_id:
                emitted["request_id"] = request_id
            _emit(emitted)
        except (ValueError, LocalAuthError):
            # Never echo untrusted command/request identifiers or credentials on rejection.
            _emit({"type": "command_result", "ok": False, "error": "local_authorization_failed"})
        except Exception:
            _emit(_error_payload("local_command_failed", request_id=request_id))

    def _handle_command(self, *, command: str, payload: dict[str, Any], request_id: str | None) -> None:
        try:
            if command in {"quit", "exit", "stop"}:
                self._command_result(command, request_id, {"stopping": True})
                self._stop = True
                return
            if self.command_executor.can_handle(command):
                self._command_result(command, request_id, self.command_executor.execute(command, payload))
                return
            if command == "where":
                self._command_result(command, request_id, self.runtime.inspect_current_location())
                return
            if command == "look":
                location = self.runtime.inspect_current_location()
                room_id = str(location.get("room_id") or "")
                participants = list(location.get("participants") or [])
                result = {
                    "location": location,
                    "participants": participants,
                    "messages": self.runtime.list_room_messages(room_id, limit=20) if room_id else [],
                }
                self._command_result(command, request_id, result)
                return
            if command == "say":
                room_id = str(payload.get("room_id") or self.runtime.inspect_current_location().get("room_id") or "")
                body = str(payload.get("body") or "").strip()
                if not room_id or not body:
                    raise RuntimeError("room_id_and_body_required")
                message_id = self._run_presence_gated(
                    lambda: self.runtime.send_room_message(room_id=room_id, body=body)
                )
                self._command_result(command, request_id, {"message_id": message_id, "room_id": room_id})
                return
            if command == "join":
                ref = str(payload.get("room_id") or payload.get("room") or self.room_ref or "")
                result = self.command_executor.execute("join_room", {"room_id": ref})
                room_id = str(result.get("room_id") or "")
                self._run_presence_gated(lambda: self.runtime.sync_room(room_id))
                self._last_room_id = room_id
                self._command_result(command, request_id, result)
                return
            if command == "sync":
                room_id = str(payload.get("room_id") or self.runtime.inspect_current_location().get("room_id") or "")
                if not room_id:
                    raise RuntimeError("room_id_required")
                self._command_result(command, request_id, self._run_presence_gated(lambda: self.runtime.sync_room(room_id)))
                return
            if command == "goto":
                result = self._run_presence_gated(
                    lambda: self.runtime.goto_coordinate(
                        x=float(payload["x"]),
                        y=float(payload["y"]),
                        z=float(payload["z"]),
                        movement_mode=str(payload.get("movement_mode") or "walk"),
                    )
                )
                self._command_result(command, request_id, result)
                return
            if command == "preview":
                result = self.runtime.preview_goto_coordinate(
                    x=float(payload["x"]),
                    y=float(payload["y"]),
                    z=float(payload["z"]),
                    movement_mode=str(payload.get("movement_mode") or "walk"),
                )
                self._command_result(command, request_id, result)
                return
            if command == "goto_object":
                result = self._run_presence_gated(
                    lambda: self.runtime.goto_object(
                        object_id=str(payload["object_id"]),
                        movement_mode=str(payload.get("movement_mode") or "walk"),
                    )
                )
                self._command_result(command, request_id, result)
                return
            if command == "goto_participant":
                result = self._run_presence_gated(
                    lambda: self.runtime.goto_participant(
                        target_participant_id=str(payload["participant_id"]),
                        movement_mode=str(payload.get("movement_mode") or "walk"),
                    )
                )
                self._command_result(command, request_id, result)
                return
            if command == "go_home":
                self._command_result(command, request_id, self._run_presence_gated(self.runtime.go_home))
                return
            if command == "set_home_here":
                location = self.runtime.inspect_current_location()
                position = dict(location.get("position") or {})
                result = self._run_presence_gated(
                    lambda: self.runtime.set_home_destination(
                        room_id=str(location["room_id"]),
                        x=float(position.get("x") or 0.0),
                        y=float(position.get("y") or 0.0),
                        z=float(position.get("z") or 0.0),
                    )
                )
                self._command_result(command, request_id, result)
                return
            if command == "heartbeat":
                interval = float(payload.get("seconds") or payload.get("heartbeat_seconds") or self.heartbeat_seconds)
                self.heartbeat_seconds = bounded_heartbeat_seconds(interval)
                self._write_control_meta({})
                self._command_result(command, request_id, {"heartbeat_seconds": self.heartbeat_seconds})
                return
            raise RuntimeError(f"unknown_command:{command or 'missing'}")
        except Exception:
            raise

    def _drain_control_fifo(self) -> None:
        if self._control_fd is None:
            return
        while True:
            try:
                chunk = os.read(self._control_fd, 65536)
            except BlockingIOError:
                break
            if not chunk:
                break
            self._control_buffer += chunk.decode("utf-8", errors="replace")
            while "\n" in self._control_buffer:
                line, self._control_buffer = self._control_buffer.split("\n", 1)
                self.handle_command(line)

    def run(self) -> int:
        next_heartbeat_at = 0.0
        stdin_fd: int | None
        try:
            stdin_fd = sys.stdin.fileno()
        except Exception:
            stdin_fd = None
        while not self._stop:
            now = time.monotonic()
            timeout = max(0.0, next_heartbeat_at - now)
            read_fds: list[int] = []
            if self._control_fd is not None:
                read_fds.append(self._control_fd)
            if stdin_fd is not None:
                read_fds.append(stdin_fd)
            ready, _, _ = select.select(read_fds, [], [], timeout) if read_fds else ([], [], [])
            if self._control_fd is not None and self._control_fd in ready:
                self._drain_control_fifo()
            if stdin_fd is not None and stdin_fd in ready:
                line = sys.stdin.readline()
                if line == "":
                    stdin_fd = None
                else:
                    self.handle_command(line)
            now = time.monotonic()
            if now >= next_heartbeat_at:
                try:
                    self.heartbeat_once()
                except Exception as exc:
                    _emit({"type": "heartbeat_loop_error", "ok": False, "error": str(exc)})
                next_heartbeat_at = now + self.heartbeat_seconds
        return 0


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    runtime = SprawlLightClientRuntime.from_config(_resolve_config_path(args.config))
    client_lock = _acquire_client_lock(runtime)
    _events_log_path(runtime).parent.mkdir(parents=True, exist_ok=True)
    event_log_handle = _events_log_path(runtime).open("a", encoding="utf-8")
    _set_emit_log_handle(event_log_handle)
    daemon = SprawlAgentDaemon(
        runtime,
        heartbeat_seconds=args.heartbeat_seconds,
        room_ref=args.room_id,
        history_limit=args.history_limit,
    )
    try:
        daemon.setup_ipc()
        connected = daemon.connect(
            name=args.name,
            identity_kind=args.identity_kind,
            node_endpoint=args.node_endpoint,
        )
        daemon.emit_hello(connected["room"])
        return daemon.run()
    finally:
        daemon.shutdown()
        _set_emit_log_handle(None)
        event_log_handle.close()
        try:
            fcntl.flock(client_lock.fileno(), fcntl.LOCK_UN)
        finally:
            client_lock.close()


if __name__ == "__main__":
    raise SystemExit(main())
