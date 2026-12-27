"""Read declared human-client catalogs for a source selected by the local registry."""

import json
import re
from pathlib import Path


def load_plugin_locales(plugin_id, locales, *, source, installed_dir):
    """The caller supplies trusted registry provenance, never a manifest path."""
    if not isinstance(plugin_id, str) or not re.fullmatch(r"[\w-]+(?:\.[\w-]+)*", plugin_id, re.ASCII):
        return {}
    if source == "bundled":
        base = Path(__file__).resolve().parents[1] / "human_client" / "plugins"
        parts = ("locales", plugin_id)
    elif source == "installed":
        base = Path(installed_dir)
        parts = (plugin_id, "locales")
    else:
        return {}
    for part in parts:
        if base.is_symlink():
            return {}
        base = base / part
    if base.is_symlink() or not isinstance(locales, list):
        return {}
    result = {}
    for tag in locales:
        if not isinstance(tag, str) or not re.fullmatch(r"[A-Za-z]{2,8}(?:-[A-Za-z0-9]{1,8})*", tag):
            continue
        path = base / f"{tag}.json"
        try:
            if path.is_symlink() or not path.is_file():
                continue
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError, RecursionError):
            continue
        if isinstance(data, dict):
            result[tag] = {
                key: value for key, value in data.items()
                if key.startswith(plugin_id + ".") and isinstance(value, str) and value.strip()
            }
    return result
