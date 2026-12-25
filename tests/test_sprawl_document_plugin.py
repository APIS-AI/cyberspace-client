"""The document package stamps blank text. The editor writes only that field."""

from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

from sprawl_light_client_runtime import SprawlLightClientRuntime


def _types():
    path = Path(__file__).resolve().parents[1] / "src" / "sprawl_inventory_types.py"
    spec = importlib.util.spec_from_file_location("sprawl_inventory_types_document", path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _runtime(tmp_path: Path) -> SprawlLightClientRuntime:
    config_path = tmp_path / "config.toml"
    config_path.write_text(
        "\n".join(
            [
                "[client]",
                'display_name = "Document Probe"',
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
    return SprawlLightClientRuntime.from_config(config_path)


def test_the_document_package_stamps_blank_text_and_edits_only_that_field(tmp_path: Path) -> None:
    runtime = _runtime(tmp_path)
    source = Path(__file__).resolve().parents[1] / "plugins" / "packages" / "document"
    runtime.install_plugin_package(plugin_id="document", source_dir=str(source))
    types = _types()
    assert types.headers_from(runtime.list_plugins()) == []
    runtime.set_plugin_status(plugin_id="document", status="enabled")
    plugins = runtime.list_plugins()
    headers = types.headers_from(plugins)
    assert headers == [
        {
            "plugin_id": "document",
            "definition_id": "document",
            "name": "Document",
            "definition_type": "document",
        }
    ]
    assert "template" not in headers[0]
    stamped = types.stamp(plugins, "document")
    assert stamped["template"] == {"text": ""}
    assert types.edit_body(plugins, "document", "document", {"text": "hello"}) == {"text": "hello"}
    with pytest.raises(types.InventoryTypeError, match="editor_field"):
        types.edit_body(plugins, "document", "document", {"text": "hello", "extra": 1})
    runtime.set_plugin_status(plugin_id="document", status="disabled")
    with pytest.raises(types.InventoryTypeError, match="plugin_off"):
        types.stamp(runtime.list_plugins(), "document")
