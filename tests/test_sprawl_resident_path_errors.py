from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

from sprawl_agent_command_executor import ResidentPathError
from sprawl_agent_daemon import SprawlAgentDaemon
import sprawl_agent_daemon as daemon_mod


def _config(tmp_path: Path) -> Path:
    path = tmp_path / "config.toml"
    path.write_text(
        "\n".join(
            [
                "[client]",
                'display_name = "Path Probe"',
                'identity_kind = "agent"',
                "",
                "[node]",
                'endpoint = "http://127.0.0.1:9"',
                "",
                "[registry]",
                'endpoint = "http://127.0.0.1:9"',
                "",
                "[storage]",
                'client_home = "."',
                'state_db = "state/client.sqlite"',
                "",
            ]
        ),
        encoding="utf-8",
    )
    return path


def _daemon(tmp_path: Path) -> SprawlAgentDaemon:
    runtime = SimpleNamespace(
        config_path=_config(tmp_path),
        paths=SimpleNamespace(
            client_home=tmp_path,
            state_db=tmp_path / "state.sqlite",
            cache_dir=tmp_path / "cache",
            keys_dir=tmp_path / "keys",
            logs_dir=tmp_path / "logs",
        ),
        list_subscriptions=lambda: [],
        get_status=lambda: {"connected": False, "session": {}},
    )
    return SprawlAgentDaemon(runtime, heartbeat_seconds=30, room_ref="", history_limit=0)


def test_daemon_keeps_the_next_tool_on_a_resident_path_error(tmp_path: Path, monkeypatch) -> None:
    daemon = _daemon(tmp_path)
    token = daemon.local_authority.provision()

    def fail(_command: str, _payload: dict) -> dict:
        raise ResidentPathError(
            "join_required",
            hint="Join a room before speaking. Connecting does not join Public.",
            next_tool="cyberspace.join_room",
            next_args={"room_id": "Public"},
        )

    daemon.command_executor.execute = fail  # type: ignore[method-assign]
    emitted: list[dict] = []
    monkeypatch.setattr(daemon_mod, "_emit", lambda payload: emitted.append(payload))
    daemon.handle_command(
        json.dumps(
            {
                "local_token": token,
                "command": "join_room",
                "room_id": "Public",
                "request_id": "req-1",
            }
        )
    )
    assert len(emitted) == 1
    assert emitted[0]["ok"] is False
    assert emitted[0]["code"] == "join_required"
    assert emitted[0]["hint"].startswith("Join a room")
    assert emitted[0]["retryable"] is False
    assert emitted[0]["next_tool"] == "cyberspace.join_room"
    assert emitted[0]["next_args"] == {"room_id": "Public"}
    assert emitted[0]["request_id"] == "req-1"
    assert "local_command_failed" not in json.dumps(emitted[0])


def test_daemon_still_hides_an_ordinary_failure(tmp_path: Path, monkeypatch) -> None:
    daemon = _daemon(tmp_path)
    token = daemon.local_authority.provision()

    def fail(_command: str, _payload: dict) -> dict:
        raise RuntimeError("secret path /home/private/key")

    daemon.command_executor.execute = fail  # type: ignore[method-assign]
    emitted: list[dict] = []
    monkeypatch.setattr(daemon_mod, "_emit", lambda payload: emitted.append(payload))
    daemon.handle_command(json.dumps({"local_token": token, "command": "join_room", "request_id": "req-2"}))
    assert emitted == [
        {
            "type": "error",
            "ok": False,
            "error": "local_command_failed",
            "request_id": "req-2",
        }
    ]


def test_agent_command_returns_the_join_envelope(tmp_path: Path) -> None:
    from fastapi.testclient import TestClient

    from sprawl_agent_client_api import create_app
    from sprawl_local_auth import LocalAuthority

    class _Rooms:
        def __init__(self) -> None:
            self.config_path = _config(tmp_path)
            self.config = SimpleNamespace(node_endpoint="http://127.0.0.1:9", poll_seconds=30)
            self.paths = SimpleNamespace(
                client_home=tmp_path,
                state_db=tmp_path / "state.sqlite",
                cache_dir=tmp_path / "cache",
                keys_dir=tmp_path / "keys",
                logs_dir=tmp_path / "logs",
            )
            self.joined: list[str] = []

        def list_rooms(self):
            return [{"room_id": "11111111-1111-1111-1111-111111111111", "title": "Main"}]

        def refresh_rooms(self):
            return self.list_rooms()

        def _default_public_room(self):
            return self.list_rooms()[0]

        def join_room(self, room_id: str) -> None:
            raise RuntimeError("no_active_client_session")

        def get_status(self):
            return {"connected": False, "session": {}}

        def list_subscriptions(self):
            return []

        def disconnect_intent_active(self):
            return False

    config = _config(tmp_path)
    token = LocalAuthority(config).provision()
    app = create_app(config, runtime=_Rooms())
    with TestClient(app) as client:
        response = client.post(
            "/agent/command",
            headers={"Authorization": "Bearer " + token},
            json={"command": "join_room", "payload": {"room_id": "Public"}},
        )
    assert response.status_code == 400
    detail = response.json()["detail"]
    assert detail["code"] == "not_connected"
    assert detail["next_tool"] == "cyberspace.connect"
    assert detail["retryable"] is False
    assert "no_active_client_session" not in json.dumps(detail)


def test_light_client_command_returns_the_accept_envelope(tmp_path: Path) -> None:
    from fastapi.testclient import TestClient

    from sprawl_light_client_api import create_app
    from sprawl_local_auth import LocalAuthority

    class _Requests:
        def __init__(self) -> None:
            self.config = SimpleNamespace(node_endpoint="http://127.0.0.1:9", poll_seconds=30)
            self.paths = SimpleNamespace(
                client_home=tmp_path,
                state_db=tmp_path / "state.sqlite",
                cache_dir=tmp_path / "cache",
                keys_dir=tmp_path / "keys",
                logs_dir=tmp_path / "logs",
            )

        def list_pending_requests(self, request_state: str = "pending"):
            return []

        def get_status(self):
            return {"connected": False, "session": {}}

        def list_subscriptions(self):
            return []

        def disconnect_intent_active(self):
            return True

        def _local_active_session(self):
            return None

    config = _config(tmp_path)
    token = LocalAuthority(config).provision()
    app = create_app(config, runtime=_Requests())
    with TestClient(app, base_url="http://localhost") as client:
        response = client.post(
            "/agent/command",
            headers={"Authorization": "Bearer " + token},
            json={"command": "accept_request", "payload": {}},
        )
    assert response.status_code == 400
    detail = response.json()["detail"]
    assert detail["code"] == "request_not_found"
    assert detail["next_tool"] == "cyberspace.requests"
    assert detail["retryable"] is False
    assert isinstance(detail["hint"], str) and detail["hint"]


def test_cli_prints_the_resident_path_envelope(capsys) -> None:
    from sprawl_cli import SprawlCliShell

    shell = SprawlCliShell.__new__(SprawlCliShell)

    def parseline(_line: str):
        raise ResidentPathError(
            "request_not_found",
            hint="That pending request is gone. Read cyberspace.requests.",
            next_tool="cyberspace.requests",
        )

    shell.parseline = parseline  # type: ignore[method-assign]
    assert shell.onecmd("accept") is False
    printed = json.loads(capsys.readouterr().out)
    assert printed["code"] == "request_not_found"
    assert printed["next_tool"] == "cyberspace.requests"
    assert printed["retryable"] is False
