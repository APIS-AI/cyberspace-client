from __future__ import annotations

from sprawl_local_auth import LocalAuthority, client_token

import argparse
import cmd
import json
import shlex
import threading
import time
from pathlib import Path
from typing import Any

from sprawl_agent_command_executor import ResidentPathError, SprawlAgentCommandExecutor
from sprawl_light_client_runtime import SprawlLightClientRuntime

SCRIPT_DIR = Path(__file__).resolve().parent
REPO_ROOT = SCRIPT_DIR.parent
DEFAULT_CONFIG_PATH = REPO_ROOT / "sprawl_client_config.example.toml"
RECOVERABLE_SESSION_ERRORS = {
    "expired_login",
    "session_token_mismatch",
    "login_not_found",
    "authentication_required",
    "participant_not_connected",
}

def _compact_runtime_status(runtime: SprawlLightClientRuntime) -> dict[str, Any]:
    getter = getattr(runtime, "get_compact_status", None)
    if callable(getter):
        return dict(getter())
    return dict(runtime.get_status())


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
    parser = argparse.ArgumentParser(description="Interactive CLI client for Cyberspace.")
    parser.add_argument("--config", default=str(DEFAULT_CONFIG_PATH), help="Path to light client config.")
    parser.add_argument("--name", default=None, help="Display name override.")
    parser.add_argument("--identity-kind", default=None, help="Identity kind override.")
    parser.add_argument("--node-endpoint", default=None, help="Node endpoint override.")
    parser.add_argument(
        "--heartbeat-seconds",
        type=float,
        default=None,
        help="Background heartbeat interval for syncing room state and printing updates.",
    )
    parser.add_argument(
        "command",
        nargs="*",
        help="Optional one-shot command. If omitted, an interactive shell starts.",
    )
    return parser.parse_args(argv)


def _ensure_connected(
    runtime: SprawlLightClientRuntime,
    *,
    name: str | None,
    identity_kind: str | None,
    node_endpoint: str | None,
) -> dict[str, Any]:
    requested_name = name or runtime.config.display_name
    try:
        status = _compact_runtime_status(runtime)
    except RuntimeError as exc:
        if str(exc) not in RECOVERABLE_SESSION_ERRORS:
            raise
        status = {"connected": False, "session": None}
    session = dict(status.get("session") or {})
    if status.get("connected"):
        active_name = str(session.get("display_name") or "")
        if name is None or active_name == str(requested_name or ""):
            try:
                runtime.refresh_manifest()
                inspect_location = getattr(runtime, "inspect_current_location", None)
                if callable(inspect_location):
                    inspect_location()
                return _compact_runtime_status(runtime)
            except RuntimeError as exc:
                if str(exc) not in RECOVERABLE_SESSION_ERRORS:
                    raise
    return runtime.connect(
        display_name=name,
        identity_kind=identity_kind,
        node_endpoint=node_endpoint,
    )


def _normalize_agent_subscriptions(runtime: SprawlLightClientRuntime) -> None:
    from sprawl_agent_client_api import apply_subscription_defaults_once

    apply_subscription_defaults_once(runtime)


def _format_position(position: dict[str, Any] | None) -> str:
    if not isinstance(position, dict):
        return "unknown"
    return "({x:.2f}, {y:.2f}, {z:.2f})".format(
        x=float(position.get("x") or 0.0),
        y=float(position.get("y") or 0.0),
        z=float(position.get("z") or 0.0),
    )


def _display_room_title(title: str | None, room_id: str | None = None) -> str:
    normalized = str(title or "").strip()
    if normalized == "Main":
        return "Public"
    return normalized or str(room_id or "unknown")


def _render_route_preview(item: dict[str, Any]) -> str:
    lines = [
        f"Distance: {float(item.get('estimated_distance_meters') or 0.0):.2f}m",
        f"ETA: {float(item.get('estimated_duration_seconds') or 0.0):.2f}s",
        f"Mode: {item.get('movement_mode') or 'walk'}",
        f"Speed limit: {float(item.get('effective_speed_limit_mps') or 0.0):.2f}m/s",
        f"Steps: {int(item.get('route_length') or 0)}",
    ]
    for step in list(item.get("route") or []):
        step_kind = str(step.get("step_kind") or "step")
        if step_kind == "portal":
            lines.append(
                f"- portal {step.get('portal_pair_id')} "
                f"{step.get('source_room_title') or step.get('source_room_id')} -> "
                f"{step.get('destination_room_title') or step.get('destination_room_id')}"
            )
            continue
        lines.append(
            f"- boundary {step.get('boundary_name')} "
            f"{step.get('source_room_title') or step.get('source_room_id')} -> "
            f"{step.get('destination_room_title') or step.get('destination_room_id')}"
        )
    return "\n".join(lines)


def _render_messages(messages: list[dict[str, Any]], *, limit: int = 10) -> str:
    lines: list[str] = []
    for item in messages[-limit:]:
        kind = str(item.get("message_kind") or "")
        sender = str(item.get("sender_display_name") or item.get("sender_identity_id") or "unknown")
        body = str(item.get("body") or "")
        if kind == "topology":
            try:
                payload = json.loads(body)
                body = f"[{payload.get('event_kind')}]"
            except Exception:
                body = "[topology]"
        lines.append(f"- {sender}: {body}")
    return "\n".join(lines) if lines else "(no messages)"


def _request_label(payload: dict[str, Any]) -> str:
    request_kind = str(payload.get("request_kind") or "").strip() or "request"
    inner = dict(payload.get("payload") or {})
    if request_kind == "group.membership":
        group_name = str(
            inner.get("group_display_name")
            or payload.get("group_display_name")
            or inner.get("display_name")
            or payload.get("subject_ref")
            or "group"
        ).strip()
        sender = str(payload.get("sender_display_name") or payload.get("sender_identity_id") or "").strip()
        if sender:
            return f"group invite: {group_name} from {sender}"
        return f"group invite: {group_name}"
    return request_kind


_PRESENCE_RENEW_INTERVAL = 30.0


def _renew_open_presence(runtime: SprawlLightClientRuntime) -> bool:
    """Heartbeat the current login. Does not open a login or replace its token."""
    checker = getattr(runtime, "disconnect_intent_active", None)
    if callable(checker):
        try:
            if checker():
                return False
        except Exception:
            return False
    local_session = getattr(runtime, "_local_active_session", None)
    session = None
    if callable(local_session):
        session = local_session() or None
    if not session:
        return False
    renewer = getattr(runtime, "renew_presence", None)
    if not callable(renewer):
        return False
    renewer()
    syncer = getattr(runtime, "_sync_registry_presence", None)
    if callable(syncer):
        syncer()
    return True


class SprawlCliShell(cmd.Cmd):
    intro = "Cyberspace CLI. Type 'help' for commands. Heartbeat watcher prints updates in the background."
    prompt = "cyberspace> "

    def __init__(self, runtime: SprawlLightClientRuntime, *, heartbeat_seconds: float = 0.0) -> None:
        super().__init__()
        self.runtime = runtime
        self.local_authority = LocalAuthority(runtime.config_path)
        self.local_authority.authorize(client_token(), "status")
        self.executor = SprawlAgentCommandExecutor(runtime)
        self.heartbeat_seconds = max(0.0, float(heartbeat_seconds or 0.0))
        self.presence_renew_seconds = _PRESENCE_RENEW_INTERVAL
        self._stop_event = threading.Event()
        self._watcher: threading.Thread | None = None
        self._presence_stop = threading.Event()
        self._presence_thread: threading.Thread | None = None
        self._output_lock = threading.Lock()
        self._last_room_id: str | None = None
        self._last_position: tuple[float, float, float] | None = None
        self._last_movement_snapshot: tuple[str, float] | None = None
        self._last_pending_matching = 0
        self._last_room_message_count = 0
        self._last_participant_count = 0
        self._seen_signatures: dict[str, str] | None = None
        self._prime_heartbeat_state()
        if self.heartbeat_seconds > 0:
            self._start_watcher()

    def emptyline(self) -> bool:
        return False

    def onecmd(self, line: str) -> bool:
        try:
            command, _, _ = self.parseline(line)
            if command and command not in {"help", "EOF", "exit", "quit"}:
                self.local_authority.authorize(client_token(), command)
            return bool(super().onecmd(line))
        except ResidentPathError as exc:
            print(json.dumps(exc.envelope(), sort_keys=True))
            return False
        except RuntimeError as exc:
            print(f"Error: {exc}")
            return False

    def preloop(self) -> None:
        self._start_presence_renew()

    def postloop(self) -> None:
        self._stop_presence_renew()
        self._stop_watcher()
        super().postloop()

    def _emit_async(self, lines: list[str]) -> None:
        if not lines:
            return
        with self._output_lock:
            self.stdout.write("\n")
            for line in lines:
                self.stdout.write(f"{line}\n")
            self.stdout.write(self.prompt)
            self.stdout.flush()

    def _card(self, command: str, **payload: Any) -> dict[str, Any]:
        return dict(self.executor.execute(command, payload))

    def _remember_signatures(self, card: dict[str, Any]) -> None:
        signatures = card.get("signatures")
        if isinstance(signatures, dict):
            self._seen_signatures = {str(key): str(value) for key, value in signatures.items()}

    def _set_subscription_mode(self, *, feature_channel: str, enabled: bool, mode: str = "default") -> None:
        try:
            self.runtime.set_subscription(
                feature_channel=feature_channel,
                enabled=enabled,
                mode=mode,
            )
        except TypeError:
            self.runtime.set_subscription(
                feature_channel=feature_channel,
                enabled=enabled,
            )

    def _print_subscriptions(self) -> None:
        items = list(self.runtime.list_subscriptions())
        if not items:
            print("(no subscriptions)")
            return
        for item in items:
            feature_channel = str(item.get("feature_channel") or "")
            enabled = bool(item.get("enabled"))
            mode = str(item.get("mode") or "default")
            state = "on" if enabled else "off"
            print(f"{feature_channel}  {state}  mode={mode}")

    def _prime_heartbeat_state(self) -> None:
        try:
            location = self.runtime.inspect_current_location()
        except Exception:
            return
        room_id = str(location.get("room_id") or "")
        if room_id:
            self._last_room_id = room_id
        position = dict(location.get("position") or {})
        if position:
            self._last_position = (
                float(position.get("x") or 0.0),
                float(position.get("y") or 0.0),
                float(position.get("z") or 0.0),
            )
        movement = self.runtime.inspect_current_movement()
        if movement:
            self._last_movement_snapshot = (
                str(movement.get("movement_id") or ""),
                round(float(movement.get("progress_ratio") or 0.0), 2),
            )
        try:
            root_card = self._card("root_card")
        except Exception:
            return
        self._last_pending_matching = int(root_card.get("pending_matching") or 0)
        domains = dict(root_card.get("domains") or {})
        self._last_room_message_count = int(dict(domains.get("room_messages") or {}).get("count") or 0)
        self._last_participant_count = int(dict(domains.get("participants") or {}).get("count") or 0)
        self._remember_signatures(root_card)
        if room_id:
            try:
                self.runtime.sync_room(room_id)
            except Exception:
                return

    def _heartbeat_once(self) -> list[str]:
        lines: list[str] = []
        try:
            location = self.runtime.inspect_current_location()
        except Exception as exc:
            return [f"[heartbeat] location error: {exc}"]
        room_id = str(location.get("room_id") or "")
        room = dict(location.get("room") or {})
        if room_id and room_id != self._last_room_id:
            lines.append(f"[room] {_display_room_title(room.get('title'), room_id)} ({room_id})")
            self._last_room_id = room_id
        position = dict(location.get("position") or {})
        if position:
            snapshot = (
                float(position.get("x") or 0.0),
                float(position.get("y") or 0.0),
                float(position.get("z") or 0.0),
            )
            if snapshot != self._last_position:
                lines.append(f"[position] {_format_position(position)}")
                self._last_position = snapshot
        if room_id:
            self.runtime.sync_room(room_id)
        root_payload: dict[str, Any] = {}
        if self._seen_signatures is not None:
            root_payload["seen"] = dict(self._seen_signatures)
        root_card = self._card("root_card", **root_payload)
        self._remember_signatures(root_card)
        pending_matching = int(root_card.get("pending_matching") or 0)
        domains = dict(root_card.get("domains") or {})
        changed_domains = set(str(item or "") for item in list(root_card.get("changed_domains") or []))
        monitored_feature_channels = {
            str(item or "") for item in list(root_card.get("monitored_feature_channels") or [])
        }
        room_messages_domain = dict(domains.get("room_messages") or {})
        participants_domain = dict(domains.get("participants") or {})
        room_message_count = int(room_messages_domain.get("count") or 0)
        participant_count = int(participants_domain.get("count") or 0)

        if "requests" in changed_domains:
            if "requests" in monitored_feature_channels:
                requests_card = self._card("requests_card", limit=3)
                for item in list(requests_card.get("items") or []):
                    label = _request_label(item)
                    lines.append(f"[request] {label}")
            elif pending_matching > 0:
                lines.append(f"[requests] pending={pending_matching}")
            self._last_pending_matching = pending_matching

        if "room_messages" in changed_domains:
            if "room_messages" in monitored_feature_channels:
                messages_card = self._card("room_messages_card", room_id=room_id or None, limit=3)
                for item in list(messages_card.get("items") or []):
                    sender = str(item.get("sender_display_name") or "unknown")
                    body = str(item.get("body") or "")
                    lines.append(f"[chat] {sender}: {body}")
            elif room_message_count > 0:
                lines.append(f"[chat] messages={room_message_count}")
            self._last_room_message_count = room_message_count

        if "participants" in changed_domains:
            if "room_presence" in monitored_feature_channels:
                participants_card = self._card("participants_card", room_id=room_id or None, limit=5)
                names = [
                    str(item.get("display_name") or item.get("participant_id") or "participant")
                    for item in list(participants_card.get("items") or [])[:3]
                ]
                label = ", ".join(names) if names else str(participant_count)
                lines.append(f"[participants] {label}")
            else:
                lines.append(f"[participants] {participant_count}")
            self._last_participant_count = participant_count
        movement = self.runtime.inspect_current_movement()
        if movement:
            movement_id = str(movement.get("movement_id") or "")
            progress = round(float(movement.get("progress_ratio") or 0.0), 2)
            snapshot = (movement_id, progress)
            if snapshot != self._last_movement_snapshot:
                lines.append(
                    f"[movement] {movement_id} -> {movement.get('destination_room_id')} "
                    f"progress={progress:.2f}"
                )
                self._last_movement_snapshot = snapshot
        else:
            self._last_movement_snapshot = None
        return lines

    def _watch_loop(self) -> None:
        while not self._stop_event.wait(self.heartbeat_seconds):
            try:
                lines = self._heartbeat_once()
            except RuntimeError as exc:
                lines = [f"[heartbeat] error: {exc}"]
            if lines:
                self._emit_async(lines)

    def _start_watcher(self) -> None:
        if self._watcher is not None:
            return
        self._watcher = threading.Thread(target=self._watch_loop, name="sprawl-cli-heartbeat", daemon=True)
        self._watcher.start()

    def _stop_watcher(self) -> None:
        self._stop_event.set()
        if self._watcher is not None:
            self._watcher.join(timeout=1.0)
            self._watcher = None

    def _presence_renew_loop(self) -> None:
        while not self._presence_stop.is_set():
            try:
                _renew_open_presence(self.runtime)
            except Exception:
                pass
            if self._presence_stop.wait(self.presence_renew_seconds):
                break

    def _start_presence_renew(self) -> None:
        if self._presence_thread is not None:
            return
        self._presence_stop.clear()
        self._presence_thread = threading.Thread(
            target=self._presence_renew_loop,
            name="sprawl-cli-presence",
            daemon=True,
        )
        self._presence_thread.start()

    def _stop_presence_renew(self) -> None:
        self._presence_stop.set()
        thread = self._presence_thread
        if thread is not None and thread is not threading.current_thread():
            thread.join(timeout=1.0)
            self._presence_thread = None

    def _resident_menu_text(self) -> str:
        """Menu text from the executor ContextGate compose path. Empty if that path fails."""
        try:
            result = dict(self.executor.execute("contextgate_envelope", {}))
        except Exception:
            return ""
        envelope = result.get("envelope")
        if not isinstance(envelope, dict):
            return ""
        for item in list(envelope.get("content") or []):
            if isinstance(item, dict) and str(item.get("field_class") or "") == "resident_menu":
                return str(item.get("value") or "")
        return ""

    def print_resident_menu(self) -> None:
        text = self._resident_menu_text()
        if text:
            print(text)

    def do_status(self, _arg: str) -> None:
        root_card = self._card("root_card")
        print(f"Connected: {bool(root_card.get('connected'))}")
        print(f"Room: {_display_room_title(root_card.get('room_title'), root_card.get('room_id'))}")
        print(f"Pending matching: {int(root_card.get('pending_matching') or 0)}")
        print(f"Pending total: {int(root_card.get('pending_total') or 0)}")
        print(f"Features: {', '.join(list(root_card.get('enabled_feature_channels') or [])) or 'none'}")
        print(f"Suggested next: {root_card.get('suggested_next') or 'none'}")
        self.print_resident_menu()

    def do_rooms(self, _arg: str) -> None:
        rooms = self.runtime.refresh_rooms()
        for room in rooms:
            print(f"{room['room_id']}  {_display_room_title(room.get('title'), room.get('room_id'))}  [{room['status']}]")

    def do_presence(self, _arg: str) -> None:
        presence = self.runtime.inspect_node_presence()
        print(f"Participants: {int(presence.get('participant_count') or 0)}")
        print(f"Nonce: {presence.get('presence_nonce')}")
        print(f"Hash: {presence.get('presence_hash')}")
        print(f"Nonce matches: {'yes' if presence.get('presence_nonce_matches') else 'no'}")
        print(f"Hash matches: {'yes' if presence.get('presence_hash_matches') else 'no'}")
        print(f"View: {presence.get('viewer_visibility_mode') or 'participant'}")
        print(f"Confidence: {presence.get('confidence_state') or 'published'}")
        print(
            "Witnesses: "
            f"{int(presence.get('other_witness_count') or 0)}/"
            f"{int(presence.get('other_visible_participant_count') or 0)}"
        )
        items = list(presence.get("items") or [])
        if not items:
            print("(none)")
            return
        for item in items:
            label = str(item.get("display_name") or item.get("participant_id") or "participant")
            suffix = " (you)" if item.get("is_self") else ""
            detail = f"{label}{suffix} [{item.get('participant_id')}]"
            if item.get("current_room_id"):
                detail += f" room={_display_room_title(item.get('current_room_title'), item.get('current_room_id'))}"
            position = item.get("position")
            if isinstance(position, dict):
                detail += f" pos={_format_position(position)}"
            print(f"- {detail}")

    def do_join(self, arg: str) -> None:
        result = self._card("join_room", room_id=str(arg or "").strip())
        room_id = str(result.get("room_id") or "")
        self.runtime.sync_room(room_id)
        title = room_id
        for room in self.runtime.list_rooms():
            if str(room.get("room_id") or "") == room_id:
                title = _display_room_title(str(room.get("title") or ""), room_id)
                break
        print(f"Joined {title} ({room_id})")

    def do_where(self, _arg: str) -> None:
        location = self.runtime.inspect_current_location()
        room = dict(location.get("room") or {})
        print(f"Room: {_display_room_title(room.get('title'), location.get('room_id'))} ({location.get('room_id')})")
        print(f"Position: {_format_position(location.get('position'))}")
        movement = location.get("active_movement")
        if isinstance(movement, dict):
            print(
                f"Travel: active -> {movement.get('destination_room_id')} "
                f"progress={float(movement.get('progress_ratio') or 0.0):.2f}"
            )

    def do_look(self, _arg: str) -> None:
        location = self.runtime.inspect_current_location()
        room_id = str(location["room_id"])
        room = dict(location.get("room") or {})
        self.runtime.sync_room(room_id)
        participants = self.runtime.list_room_participants(room_id)
        messages = self.runtime.list_room_messages(room_id, limit=20)
        print(f"{_display_room_title(room.get('title'), room_id)} ({room_id})")
        print(f"Position: {_format_position(location.get('position'))}")
        print("Participants:")
        if participants:
            for item in participants:
                print(f"- {item.get('role_label') or item.get('participant_id')} [{item.get('membership_state')}]")
        else:
            print("(none)")
        print("Adjacencies:")
        adjacencies = list(location.get("adjacencies") or [])
        if adjacencies:
            for item in adjacencies:
                allowed = "open" if item.get("movement_allowed") else "blocked"
                print(
                    f"- {item.get('boundary_name')} -> "
                    f"{_display_room_title(item.get('adjacent_room_title'), item.get('adjacent_room_id'))} "
                    f"[{allowed}]"
                )
        else:
            print("(none)")
        print("Portals:")
        portals = list(location.get("portals") or [])
        if portals:
            for item in portals:
                print(f"- {item.get('portal_pair_id')} [{item.get('effective_access_mode')}]")
        else:
            print("(none)")
        print("Messages:")
        print(_render_messages(messages))

    def do_scene(self, arg: str) -> None:
        card = str(arg or "").strip() or "current_room"
        result = self._card("scene", card=card)
        print(json.dumps(result, sort_keys=True))

    def do_move(self, arg: str) -> None:
        parts = shlex.split(arg or "")
        movement_mode = "walk"
        if parts and parts[-1] in {"walk", "run"}:
            movement_mode = parts[-1]
            parts = parts[:-1]
        if len(parts) == 4 and parts[0] == "abs":
            payload = {
                "form": "absolute",
                "target_x": float(parts[1]),
                "target_y": float(parts[2]),
                "target_z": float(parts[3]),
            }
        elif len(parts) == 3 and parts[0] != "abs":
            payload = {
                "form": "delta",
                "dx": float(parts[0]),
                "dy": float(parts[1]),
                "dz": float(parts[2]),
            }
        else:
            print("Usage: move <dx> <dy> <dz> [walk|run]")
            print("       move abs <x> <y> <z> [walk|run]")
            return
        room_raw = self.runtime.get_compact_status()["current_room_id"]
        room_id = str(room_raw) if room_raw else ""
        result = self._card("move", room_id=room_id, movement_mode=movement_mode, **payload)
        print(json.dumps(result, sort_keys=True))

    def do_traverse(self, arg: str) -> None:
        parts = shlex.split(arg or "")
        if len(parts) != 1:
            print("Usage: traverse <portal_id>")
            return
        portal_id = parts[0]
        result = self._card("traverse", portal_id=portal_id)
        print(json.dumps(result, sort_keys=True))

    def do_stream(self, arg: str) -> None:
        parts = shlex.split(arg or "")
        if len(parts) != 2 or parts[0] not in {"room_messages", "positions"}:
            print("Usage: stream <room_messages|positions> now")
            print("       stream <room_messages|positions> <cursor-json>")
            return
        name, second = parts
        if second == "now":
            result = self._card("stream", name=name, start_at_now=True)
            print(json.dumps(result, sort_keys=True))
            return
        try:
            cursor = json.loads(second)
        except json.JSONDecodeError:
            print("Usage: stream <room_messages|positions> now")
            print("       stream <room_messages|positions> <cursor-json>")
            return
        if not isinstance(cursor, dict):
            print("Usage: stream <room_messages|positions> now")
            print("       stream <room_messages|positions> <cursor-json>")
            return
        result = self._card("stream", name=name, cursor=cursor)
        print(json.dumps(result, sort_keys=True))

    def do_rezzed(self, arg: str) -> None:
        parts = shlex.split(arg or "")
        if len(parts) != 1:
            print("Usage: rezzed <parcel_id>")
            return
        result = self._card("rezzed", parcel_id=parts[0])
        print(json.dumps(result, sort_keys=True))

    def do_take(self, arg: str) -> None:
        parts = shlex.split(arg or "")
        if len(parts) != 1:
            print("Usage: take <artifact_id>")
            return
        result = self._card("take", artifact_id=parts[0])
        print(json.dumps(result, sort_keys=True))

    def do_copy(self, arg: str) -> None:
        parts = shlex.split(arg or "")
        if len(parts) != 1:
            print("Usage: copy <artifact_id>")
            return
        result = self._card("copy", artifact_id=parts[0])
        print(json.dumps(result, sort_keys=True))

    def do_lock(self, arg: str) -> None:
        parts = shlex.split(arg or "")
        if len(parts) != 1:
            print("Usage: lock <artifact_id>")
            return
        result = self._card("lock", artifact_id=parts[0])
        print(json.dumps(result, sort_keys=True))

    def do_unlock(self, arg: str) -> None:
        parts = shlex.split(arg or "")
        if len(parts) != 1:
            print("Usage: unlock <artifact_id>")
            return
        result = self._card("unlock", artifact_id=parts[0])
        print(json.dumps(result, sort_keys=True))

    def do_read(self, arg: str) -> None:
        parts = shlex.split(arg or "")
        if len(parts) != 1:
            print("Usage: read <artifact_id>")
            return
        result = self._card("read", artifact_id=parts[0])
        print(json.dumps(result, sort_keys=True))

    def do_delete(self, arg: str) -> None:
        parts = shlex.split(arg or "")
        if len(parts) != 1:
            print("Usage: delete <artifact_id>")
            return
        result = self._card("delete", artifact_id=parts[0])
        print(json.dumps(result, sort_keys=True))

    def _grant_payload(self, arg: str, usage: str) -> dict[str, Any] | None:
        parts = shlex.split(arg or "")
        if len(parts) not in (3, 4):
            print(usage)
            return None
        payload: dict[str, Any] = {
            "action": parts[0],
            "subject_kind": parts[1],
            "subject_id": parts[2],
        }
        if len(parts) == 4:
            payload["artifact_id"] = parts[3]
        return payload

    def do_grant(self, arg: str) -> None:
        usage = "Usage: grant <action> <identity|group> <subject_id> [artifact_id]"
        payload = self._grant_payload(arg, usage)
        if payload is None:
            return
        result = self._card("grant", **payload)
        print(json.dumps(result, sort_keys=True))

    def do_revoke(self, arg: str) -> None:
        usage = "Usage: revoke <action> <identity|group> <subject_id> [artifact_id]"
        payload = self._grant_payload(arg, usage)
        if payload is None:
            return
        result = self._card("revoke", **payload)
        print(json.dumps(result, sort_keys=True))

    def do_grants(self, arg: str) -> None:
        parts = shlex.split(arg or "")
        if len(parts) > 1:
            print("Usage: grants [artifact_id]")
            return
        payload: dict[str, Any] = {}
        if parts:
            payload["artifact_id"] = parts[0]
        result = self._card("grants", **payload)
        print(json.dumps(result, sort_keys=True))

    def do_place(self, arg: str) -> None:
        parts = shlex.split(arg or "")
        usage = "Usage: place <parcel_id> <object_id> <x> <y> <z> [rx ry rz]"
        if len(parts) not in (5, 8):
            print(usage)
            return
        try:
            numbers = [float(part) for part in parts[2:]]
        except ValueError:
            print(usage)
            return
        payload: dict[str, Any] = {
            "parcel_id": parts[0],
            "object_id": parts[1],
            "x": numbers[0],
            "y": numbers[1],
            "z": numbers[2],
        }
        if len(numbers) == 6:
            payload["rotation_x"] = numbers[3]
            payload["rotation_y"] = numbers[4]
            payload["rotation_z"] = numbers[5]
        result = self._card("place", **payload)
        print(json.dumps(result, sort_keys=True))

    def do_edit(self, arg: str) -> None:
        parts = shlex.split(arg or "")
        usage = (
            "Usage: edit <artifact_id> <x> <y> <z> [rx ry rz]\n"
            "       edit <artifact_id> rotation <rx> <ry> <rz>"
        )
        payload: dict[str, Any] | None = None
        try:
            if len(parts) in (4, 7):
                numbers = [float(part) for part in parts[1:4]]
                payload = {
                    "artifact_id": parts[0],
                    "x": numbers[0],
                    "y": numbers[1],
                    "z": numbers[2],
                }
                if len(parts) == 7:
                    turns = [float(part) for part in parts[4:]]
                    payload["rotation_x"] = turns[0]
                    payload["rotation_y"] = turns[1]
                    payload["rotation_z"] = turns[2]
            elif len(parts) == 5 and parts[1] == "rotation":
                turns = [float(part) for part in parts[2:]]
                payload = {
                    "artifact_id": parts[0],
                    "rotation_x": turns[0],
                    "rotation_y": turns[1],
                    "rotation_z": turns[2],
                }
        except ValueError:
            payload = None
        if payload is None:
            print(usage)
            return
        result = self._card("edit", **payload)
        print(json.dumps(result, sort_keys=True))

    def do_inventory(self, arg: str) -> None:
        if shlex.split(arg or ""):
            print("Usage: inventory")
            return
        result = self._card("inventory")
        print(json.dumps(result, sort_keys=True))

    def do_inventory_skeleton(self, arg: str) -> None:
        if shlex.split(arg or ""):
            print("Usage: inventory_skeleton")
            return
        result = self._card("inventory_skeleton")
        print(json.dumps(result, sort_keys=True))

    def do_inventory_folder(self, arg: str) -> None:
        parts = shlex.split(arg or "")
        if len(parts) != 1:
            print("Usage: inventory_folder <path>")
            return
        result = self._card("inventory_folder", path=parts[0])
        print(json.dumps(result, sort_keys=True))

    def do_inventory_folder_create(self, arg: str) -> None:
        parts = shlex.split(arg or "")
        if len(parts) != 2:
            print("Usage: inventory_folder_create <parent_path> <name>")
            return
        result = self._card("inventory_folder_create", parent_path=parts[0], name=parts[1])
        print(json.dumps(result, sort_keys=True))

    def do_inventory_move(self, arg: str) -> None:
        parts = shlex.split(arg or "")
        if len(parts) != 2:
            print("Usage: inventory_move <object_id> <folder_path>")
            return
        result = self._card("inventory_move", object_id=parts[0], folder_path=parts[1])
        print(json.dumps(result, sort_keys=True))

    def do_inventory_copy_into(self, arg: str) -> None:
        parts = shlex.split(arg or "")
        if len(parts) != 2:
            print("Usage: inventory_copy_into <object_id> <folder_path>")
            return
        result = self._card("inventory_copy_into", object_id=parts[0], folder_path=parts[1])
        print(json.dumps(result, sort_keys=True))

    def do_inventory_types(self, arg: str) -> None:
        if shlex.split(arg or ""):
            print("Usage: inventory_types")
            return
        result = self._card("inventory_types")
        print(json.dumps(result, sort_keys=True))

    def do_inventory_create(self, arg: str) -> None:
        parts = shlex.split(arg or "")
        if len(parts) != 2:
            print("Usage: inventory_create <plugin_id> <folder_path>")
            return
        result = self._card("inventory_create", plugin_id=parts[0], folder_path=parts[1])
        print(json.dumps(result, sort_keys=True))

    def do_inventory_edit(self, arg: str) -> None:
        parts = shlex.split(arg or "")
        usage = "Usage: inventory_edit <object_id> <body-json>"
        if len(parts) != 2:
            print(usage)
            return
        try:
            body = json.loads(parts[1])
        except json.JSONDecodeError:
            print(usage)
            return
        if type(body) is not dict:
            print(usage)
            return
        result = self._card("inventory_edit", object_id=parts[0], body=body)
        print(json.dumps(result, sort_keys=True))

    def do_inventory_read(self, arg: str) -> None:
        parts = shlex.split(arg or "")
        if len(parts) != 1:
            print("Usage: inventory_read <object_id>")
            return
        result = self._card("inventory_read", object_id=parts[0])
        print(json.dumps(result, sort_keys=True))

    def do_movement(self, _arg: str) -> None:
        movement = self.runtime.inspect_current_movement()
        if not movement:
            print("No active movement.")
            return
        print(f"Movement: {movement.get('movement_id')}")
        print(f"From: {movement.get('source_room_id')}")
        print(f"To: {movement.get('destination_room_id')}")
        print(f"Mode: {movement.get('movement_mode')}")
        print(f"ETA: {movement.get('estimated_arrival_at')}")
        print(f"Progress: {float(movement.get('progress_ratio') or 0.0):.2f}")

    def do_say(self, arg: str) -> None:
        parts = shlex.split(arg or "")
        if not parts:
            print("Usage: say <message>")
            return
        mode = "say"
        if parts[0].lower() in {"whisper", "shout", "say"}:
            mode = parts[0].lower()
            parts = parts[1:]
        body = " ".join(parts).strip()
        if not body:
            print("Usage: say <message>")
            return
        location = self.runtime.inspect_current_location()
        room_id = str(location["room_id"])
        message_id = self.runtime.send_room_message(room_id=room_id, body=body, chat_mode=mode)
        self.runtime.sync_room(room_id)
        print(f"Sent message {message_id}")

    def do_status_line(self, arg: str) -> None:
        text = arg or ""
        if text.strip() == "":
            item = self.runtime.status_line()
        elif text.strip() == "-":
            item = self.runtime.set_status_line(text="")
        else:
            item = self.runtime.set_status_line(text=text.strip())
        shown = str(item.get("text") or "")
        print(shown if shown else "(no status line)")

    def do_goto(self, arg: str) -> None:
        parts = shlex.split(arg)
        if len(parts) not in {3, 4}:
            print("Usage: goto <x> <y> <z> [walk|run]")
            return
        x, y, z = (float(parts[0]), float(parts[1]), float(parts[2]))
        movement_mode = parts[3] if len(parts) == 4 else "walk"
        item = self.runtime.goto_coordinate(x=x, y=y, z=z, movement_mode=movement_mode)
        movement = dict(item.get("movement") or {})
        preview = dict(item.get("route_preview") or {})
        print(
            f"Travel started: {movement.get('movement_id')} "
            f"eta={preview.get('estimated_duration_seconds')}s "
            f"route_steps={preview.get('route_length')}"
        )

    def do_preview(self, arg: str) -> None:
        parts = shlex.split(arg)
        if len(parts) not in {3, 4}:
            print("Usage: preview <x> <y> <z> [walk|run]")
            return
        x, y, z = (float(parts[0]), float(parts[1]), float(parts[2]))
        movement_mode = parts[3] if len(parts) == 4 else "walk"
        preview = self.runtime.preview_goto_coordinate(x=x, y=y, z=z, movement_mode=movement_mode)
        print(_render_route_preview(preview))

    def do_goto_object(self, arg: str) -> None:
        parts = shlex.split(arg)
        if len(parts) not in {1, 2}:
            print("Usage: goto_object <object_id> [walk|run]")
            return
        item = self.runtime.goto_object(object_id=parts[0], movement_mode=parts[1] if len(parts) == 2 else "walk")
        movement = dict(item.get("movement") or {})
        print(f"Travel started: {movement.get('movement_id')}")

    def do_goto_participant(self, arg: str) -> None:
        parts = shlex.split(arg)
        if len(parts) not in {1, 2}:
            print("Usage: goto_participant <participant_id> [walk|run]")
            return
        item = self.runtime.goto_participant(
            target_participant_id=parts[0],
            movement_mode=parts[1] if len(parts) == 2 else "walk",
        )
        movement = dict(item.get("movement") or {})
        print(f"Travel started: {movement.get('movement_id')}")

    def do_go_home(self, _arg: str) -> None:
        result = self.runtime.go_home()
        location = dict(result.get("location") or {})
        room = dict(location.get("room") or {})
        print(
            f"Returned home to {_display_room_title(room.get('title'), location.get('room_id'))} "
            f"at {_format_position(location.get('position'))}"
        )

    def do_set_home_here(self, _arg: str) -> None:
        location = self.runtime.inspect_current_location()
        position = dict(location.get("position") or {})
        if not position:
            print("Current position unknown.")
            return
        result = self.runtime.set_home_destination(
            room_id=str(location["room_id"]),
            x=float(position.get("x") or 0.0),
            y=float(position.get("y") or 0.0),
            z=float(position.get("z") or 0.0),
        )
        home = dict(result.get("home_destination") or {})
        print(f"Home set to {home.get('room_id')} at {_format_position(home)}")

    def do_sync(self, _arg: str) -> None:
        location = self.runtime.inspect_current_location()
        result = self.runtime.sync_room(str(location["room_id"]))
        print(json.dumps(result, ensure_ascii=True))

    def do_requests(self, _arg: str) -> None:
        requests = list(self.runtime.list_consent_requests(request_state="pending"))
        if not requests:
            print("(no pending requests)")
            return
        for item in requests:
            request_id = str(item.get("request_id") or "")
            label = _request_label(item)
            print(f"{request_id}  {label}")

    def do_accept_request(self, arg: str) -> None:
        payload: dict[str, Any] = {}
        text = str(arg or "").strip()
        if text:
            payload["request_id"] = text
        print(json.dumps(self._card("accept_request", **payload), ensure_ascii=True))

    def do_decline_request(self, arg: str) -> None:
        payload: dict[str, Any] = {}
        text = str(arg or "").strip()
        if text:
            payload["request_id"] = text
        print(json.dumps(self._card("decline_request", **payload), ensure_ascii=True))

    def do_accept_group_invite(self, arg: str) -> None:
        group_id = str(arg or "").strip()
        if not group_id:
            print("Usage: accept_group_invite <group_id>")
            return
        self.runtime.accept_group_invitation(group_id=group_id)
        print(f"Accepted group invitation for {group_id}")

    def do_decline_group_invite(self, arg: str) -> None:
        group_id = str(arg or "").strip()
        if not group_id:
            print("Usage: decline_group_invite <group_id>")
            return
        self.runtime.decline_group_invitation(group_id=group_id)
        print(f"Declined group invitation for {group_id}")

    def do_subscriptions(self, _arg: str) -> None:
        self._print_subscriptions()

    def do_subscribe(self, arg: str) -> None:
        parts = shlex.split(arg)
        if not parts:
            print("Usage: subscribe <feature_channel> [default|monitor]")
            return
        feature_channel = str(parts[0]).strip()
        mode = str(parts[1]).strip().lower() if len(parts) > 1 else "default"
        self._set_subscription_mode(feature_channel=feature_channel, enabled=True, mode=mode)
        print(f"Subscribed {feature_channel} mode={mode}")

    def do_unsubscribe(self, arg: str) -> None:
        feature_channel = str(arg or "").strip()
        if not feature_channel:
            print("Usage: unsubscribe <feature_channel>")
            return
        self._set_subscription_mode(feature_channel=feature_channel, enabled=False, mode="default")
        print(f"Unsubscribed {feature_channel}")

    def do_monitor(self, arg: str) -> None:
        feature_channel = str(arg or "").strip()
        if not feature_channel:
            print("Usage: monitor <feature_channel>")
            return
        self._set_subscription_mode(feature_channel=feature_channel, enabled=True, mode="monitor")
        print(f"Monitoring {feature_channel}")

    def do_unmonitor(self, arg: str) -> None:
        feature_channel = str(arg or "").strip()
        if not feature_channel:
            print("Usage: unmonitor <feature_channel>")
            return
        self._set_subscription_mode(feature_channel=feature_channel, enabled=True, mode="default")
        print(f"Monitoring disabled for {feature_channel}")

    def do_heartbeat(self, arg: str) -> None:
        value = str(arg or "").strip().lower()
        if not value:
            print(f"Heartbeat: {self.heartbeat_seconds:.2f}s")
            return
        if value in {"off", "0", "stop"}:
            self.heartbeat_seconds = 0.0
            self._stop_watcher()
            print("Heartbeat disabled.")
            return
        interval = float(value)
        if interval <= 0:
            self.heartbeat_seconds = 0.0
            self._stop_watcher()
            print("Heartbeat disabled.")
            return
        self.heartbeat_seconds = interval
        self._stop_event = threading.Event()
        self._start_watcher()
        print(f"Heartbeat set to {self.heartbeat_seconds:.2f}s.")

    def do_exit(self, _arg: str) -> bool:
        return True

    def do_quit(self, _arg: str) -> bool:
        return True


def _launch_shell(shell: SprawlCliShell, command: list[str] | None) -> None:
    """Interactive startup prints the resident menu once. A one-shot command does not."""
    if command:
        shell.onecmd(" ".join(command))
        return
    shell.print_resident_menu()
    shell.cmdloop()


def main() -> int:
    args = parse_args()
    config_path = _resolve_config_path(args.config)
    LocalAuthority(config_path).authorize(client_token(), "connect", {
        "display_name": args.name, "identity_kind": args.identity_kind,
        "node_endpoint": args.node_endpoint,
    })
    runtime = SprawlLightClientRuntime.from_config(config_path)
    _ensure_connected(
        runtime,
        name=args.name,
        identity_kind=args.identity_kind,
        node_endpoint=args.node_endpoint,
    )
    if str(args.identity_kind or getattr(runtime.config, "identity_kind", "") or "").strip().lower() == "agent":
        _normalize_agent_subscriptions(runtime)
    runtime.refresh_rooms()
    heartbeat_seconds = (
        float(args.heartbeat_seconds)
        if args.heartbeat_seconds is not None
        else float(getattr(runtime.config, "poll_seconds", 5) or 5)
    )
    shell = SprawlCliShell(runtime, heartbeat_seconds=0.0 if args.command else heartbeat_seconds)
    _launch_shell(shell, list(args.command) if args.command else None)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
