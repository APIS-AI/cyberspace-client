from __future__ import annotations

import json
from pathlib import Path

from sprawl_light_client_runtime import attribute_plugin_output
from sprawl_plugin_surface import classify_plugin_url, present_plugin_surface


def _surface(markup: str) -> dict:
    return present_plugin_surface({"html": markup})


def test_script_svg_and_handlers_do_not_become_markup() -> None:
    surface = _surface(
        "<p>Hello</p><script>document.cookie='stolen'</script>"
        "<svg onload=\"alert(1)\"><script>alert(1)</script></svg>"
        "<img src=x onerror=\"fetch('/agent/command')\">"
    )
    rendered = json.dumps(surface)
    assert surface["trust"] == "untrusted"
    assert surface["source"] == "plugin"
    assert surface["text"] == "Hello"
    assert surface["links"] == []
    assert "html" not in surface
    assert "cookie" not in surface
    assert "document.cookie" not in rendered
    assert "onerror" not in rendered
    assert "alert" not in rendered
    assert "/agent/command" not in rendered
    assert "script" in surface["rejected"]
    assert "svg" in surface["rejected"]
    assert "event_handler" in surface["rejected"]
    assert "image_fetch" in surface["rejected"]


def test_unsafe_schemes_and_internal_destinations_are_not_links() -> None:
    cases = {
        "javascript:alert(1)": "javascript_url",
        "JavaScript:alert(1)": "javascript_url",
        "data:text/html,<script>alert(1)</script>": "data_url",
        "blob:https://example.com/id": "blob_url",
        "file:///etc/passwd": "file_url",
        "http://127.0.0.1:9132/agent/command": "internal_destination",
        "http://[::1]/agent/command": "internal_destination",
        "http://localhost/secret": "internal_destination",
        "http://10.1.2.3/admin": "internal_destination",
        "http://192.168.0.5/": "internal_destination",
        "http://169.254.169.254/latest/meta-data/": "metadata_address",
        "http://metadata.google.internal/computeMetadata/v1/": "metadata_host",
        "http://2130706433/": "internal_destination",
        "/agent/command": "relative_url",
        "https://user:s3cret@example.com/path": "credential_in_url",
    }
    for raw, reason in cases.items():
        kind, target = classify_plugin_url(raw)
        assert kind == reason, raw
        assert target == ""
        surface = _surface(f'<a href="{raw}">go</a>')
        rendered = json.dumps(surface)
        assert surface["links"] == []
        assert reason in surface["rejected"]
        assert "s3cret" not in rendered
        assert "alert(1)" not in rendered
        assert "169.254.169.254" not in rendered
        assert "127.0.0.1" not in rendered


def test_public_link_and_markdown_stay_visible_without_controls() -> None:
    kind, target = classify_plugin_url("https://example.com/docs")
    assert kind == "ok"
    assert target == "https://example.com/docs"
    surface = _surface(
        '<a href="https://example.com/docs" onclick="runAgentCommand(\'set_plugin_status\')">Docs</a>'
        '<form action="http://127.0.0.1:9132/agent/command"><button>Disable</button></form>'
        " See [notes](https://example.com/notes) and ![pic](javascript:alert(1))"
    )
    assert surface["links"] == [
        {"text": "Docs", "href": "https://example.com/docs"},
        {"text": "notes", "href": "https://example.com/notes"},
    ]
    assert "Docs" in surface["text"]
    assert "Disable" in surface["text"]
    assert "runAgentCommand" not in json.dumps(surface)
    assert "127.0.0.1" not in json.dumps(surface)
    assert "client_control" in surface["rejected"]
    assert "javascript_url" in surface["rejected"]
    assert "image_fetch" in surface["rejected"]


def test_plugin_result_surface_keeps_text_and_drops_secrets() -> None:
    attributed = attribute_plugin_output(
        "gate",
        {
            "message": "<script>document.cookie</script>pong",
            "session_token": "session-secret",
            "href": "http://127.0.0.1:9132/agent/command",
            "note": "See [docs](https://example.com/docs)",
        },
    )
    rendered = json.dumps(attributed)
    assert attributed["body"]["message"].startswith("<script>")
    assert attributed["surface"]["text"] == "pong\nSee docs"
    assert attributed["surface"]["links"] == [
        {"text": "docs", "href": "https://example.com/docs"}
    ]
    assert "session-secret" not in rendered
    assert "document.cookie" not in json.dumps(attributed["surface"])
    assert "127.0.0.1" not in json.dumps(attributed["surface"])
    assert "credential_field" in attributed["surface"]["rejected"]
    assert "internal_destination" in attributed["surface"]["rejected"]


def test_browser_page_does_not_run_plugin_markup() -> None:
    page = (Path(__file__).resolve().parents[1] / "app.js").read_text(encoding="utf-8")
    assert "_renderers" not in page
    assert "registerRenderer(kind" not in page
    assert "innerHTML = `" not in page
    assert "insertAdjacentHTML" not in page
    assert "document.write" not in page
    assert "eval(" not in page
    assert "new Function" not in page
    assert "registerRenderer() {}" in page
