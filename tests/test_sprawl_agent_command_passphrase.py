"""A human account connect forwards the passphrase and never echoes it."""
from __future__ import annotations

from pathlib import Path
from unittest.mock import Mock

from fastapi.testclient import TestClient
from client_test_support import client_at

from sprawl_light_client_api import create_app


def _app(tmp_path: Path):
    config = tmp_path / "config.toml"
    config.write_text('[client]\ndisplay_name = "Human Desk"\n', encoding="utf-8")
    runtime = Mock()
    runtime.config_path = config
    runtime.get_status.return_value = {"connected": False}
    app = create_app(config, runtime=runtime)
    return app, runtime


def _login(client: TestClient) -> None:
    registered = client.post(
        "/account/register",
        json={"first_name": "Mina", "surname": "Harbor", "password": "password1"},
    )
    assert registered.status_code == 200, registered.text


def test_connect_passphrase_reaches_the_executor_but_not_the_reply(tmp_path: Path) -> None:
    app, runtime = _app(tmp_path)
    runtime.connect.return_value = {"connected": True, "session": {"display_name": "Mina Harbor"}}
    with client_at(app) as client:
        _login(client)
        connected = client.post(
            "/agent/command",
            json={"command": "connect", "payload": {"passphrase": "correct horse"}},
        )
        assert connected.status_code == 200, connected.text
        assert runtime.connect.call_args.kwargs["passphrase"] == "correct horse"
        assert "correct horse" not in connected.text


def test_a_failed_connect_does_not_echo_the_passphrase(tmp_path: Path) -> None:
    app, runtime = _app(tmp_path)
    runtime.connect.side_effect = RuntimeError("key_password_invalid")
    with client_at(app) as client:
        _login(client)
        refused = client.post(
            "/agent/command",
            json={"command": "connect", "payload": {"passphrase": "correct horse"}},
        )
        assert refused.status_code == 400
        assert "key_password_invalid" in refused.text
        assert "correct horse" not in refused.text


def test_a_human_account_cannot_connect_with_a_recovery_phrase(tmp_path: Path) -> None:
    app, runtime = _app(tmp_path)
    with client_at(app) as client:
        _login(client)
        denied = client.post(
            "/agent/command",
            json={"command": "connect", "payload": {"recovery_phrase": "alpha beta"}},
        )
        assert denied.status_code == 403
        runtime.connect.assert_not_called()
