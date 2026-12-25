"""The ContextGate pull script prints a block and refuses anything off loopback."""

from __future__ import annotations

import importlib.util
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "skills" / "contextgate" / "scripts" / "contextgate_pull.py"


def load_pull():
    spec = importlib.util.spec_from_file_location("contextgate_pull", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


pull = load_pull()


class _Server(ThreadingHTTPServer):
    def __init__(self, handler):
        super().__init__(("127.0.0.1", 0), handler)
        self.requests = []


def serve(handler):
    server = _Server(handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server


def write_config(tmp_path: Path, port: int, host: str = "127.0.0.1") -> Path:
    path = tmp_path / "config.toml"
    path.write_text(f'[agent_client]\nhost = "{host}"\nport = {port}\n')
    return path


def test_listen_address_rejects_a_remote_host():
    with pytest.raises(pull.PullError):
        pull.listen_address({"agent_client": {"host": "10.1.2.3", "port": 9131}})


def test_pull_prints_the_block_and_hides_the_token(tmp_path, capsys, monkeypatch):
    token = "tok-contextgate-hidden"

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            self.server.requests.append((self.command, self.path, self.headers.get("Authorization")))
            body = json.dumps(
                {"ok": True, "format": "render", "rendered": "<CONTEXTGATE_CYBERSPACE>\n{}\n</CONTEXTGATE_CYBERSPACE>"}
            ).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, fmt, *args):
            return

    server = serve(Handler)
    path = write_config(tmp_path, server.server_address[1])
    monkeypatch.setenv("SPRAWL_LOCAL_TOKEN", token)
    try:
        assert pull.main(["--config", str(path)]) == 0
    finally:
        server.shutdown()
    captured = capsys.readouterr()
    assert captured.out.startswith("<CONTEXTGATE_CYBERSPACE>")
    assert token not in captured.out and token not in captured.err
    assert server.requests[0][0] == "GET"
    assert "format=render" in server.requests[0][1]
    assert "compact=true" in server.requests[0][1]
    assert server.requests[0][2] == "Bearer " + token


def test_expand_posts_focus_then_prints(tmp_path, capsys, monkeypatch):
    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            length = int(self.headers.get("Content-Length") or 0)
            self.server.requests.append(json.loads(self.rfile.read(length)))
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(b'{"ok": true, "result": {}}')

        def do_GET(self):
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b'{"ok": true, "rendered": "<CONTEXTGATE_CYBERSPACE>focused</CONTEXTGATE_CYBERSPACE>"}')

        def log_message(self, fmt, *args):
            return

    server = serve(Handler)
    path = write_config(tmp_path, server.server_address[1])
    monkeypatch.setenv("SPRAWL_LOCAL_TOKEN", "resident")
    try:
        assert pull.main(["--config", str(path), "expand", "participant", "kimmy"]) == 0
    finally:
        server.shutdown()
    assert server.requests == [
        {
            "command": "contextgate_focus",
            "payload": {"action": "expand_participant", "participant_id": "kimmy"},
        }
    ]
    assert capsys.readouterr().out.strip().endswith("</CONTEXTGATE_CYBERSPACE>")


def test_missing_token_exits_without_a_block(tmp_path, capsys, monkeypatch):
    path = write_config(tmp_path, 9)
    monkeypatch.delenv("SPRAWL_LOCAL_TOKEN", raising=False)
    assert pull.main(["--config", str(path)]) == 1
    captured = capsys.readouterr()
    assert captured.out == ""
    assert "SPRAWL_LOCAL_TOKEN" in captured.err


def test_redirect_is_refused(tmp_path, capsys, monkeypatch):
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(302)
            self.send_header("Location", "http://127.0.0.1/elsewhere")
            self.end_headers()

        def log_message(self, fmt, *args):
            return

    server = serve(Handler)
    path = write_config(tmp_path, server.server_address[1])
    monkeypatch.setenv("SPRAWL_LOCAL_TOKEN", "resident")
    try:
        assert pull.main(["--config", str(path)]) == 1
    finally:
        server.shutdown()
    captured = capsys.readouterr()
    assert captured.out == ""
    assert "redirect_refused" in captured.err
