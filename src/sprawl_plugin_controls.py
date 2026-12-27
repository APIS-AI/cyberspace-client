"""WS2A local manifest validation and locale loading for human-client plugin controls.

Connects ``sprawl_plugin_locales.load_plugin_locales()`` to local plugin manifest
validation without touching node protocols or allowing node-declared controls.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import sprawl_plugin_locales as plugin_locales

RESERVED_HOST_PREFIXES = (
    "walk.",
    "camera.",
    "minimap.",
    "desk.",
    "ui.",
    "chat.",
    "system.",
    "movement.",
    "builder.draft.",
)

VALID_CONTEXTS = frozenset(
    {"walking", "perspective", "parcel", "desk", "driving", "builder_draft"}
)
PLUGIN_ALLOWED_CONTEXTS = frozenset({"walking", "perspective", "parcel", "driving"})
VALID_INPUT_TYPES = frozenset({"press", "hold"})
VALID_MODIFIERS = frozenset({"Alt", "Control", "Meta", "Shift"})

RESERVED_BARE_CODES = frozenset(
    {
        "Escape",
        "Tab",
        "MetaLeft",
        "MetaRight",
        "CapsLock",
        "ContextMenu",
        "F5",
        "F11",
        "F12",
    }
)
RESERVED_CTRL_CODES = frozenset(
    {
        "KeyC",
        "KeyV",
        "KeyX",
        "KeyA",
        "KeyZ",
        "KeyY",
        "KeyR",
        "KeyT",
        "KeyW",
        "KeyN",
        "KeyL",
        "KeyP",
        "KeyF",
        "KeyK",
        "Equal",
        "Minus",
        "Digit0",
        "NumpadAdd",
        "NumpadSubtract",
    }
)
RESERVED_CTRL_SHIFT_CODES = frozenset({"KeyI", "KeyJ", "KeyC", "KeyR"})

_PLUGIN_ID_RE = re.compile(r"[\w-]+(?:\.[\w-]+)*", re.ASCII)
_CODE_RE = re.compile(r"^[A-Za-z][A-Za-z0-9]+$")


def is_reserved_host_prefix(action_id: str) -> bool:
    if not isinstance(action_id, str) or not action_id:
        return False
    return any(action_id.startswith(prefix) for prefix in RESERVED_HOST_PREFIXES)


def normalize_binding(binding: Any) -> dict[str, Any] | None:
    if binding is None:
        return None
    if isinstance(binding, str):
        code = binding.strip()
        if not _CODE_RE.match(code):
            return None
        return {"code": code, "modifiers": []}
    if not isinstance(binding, dict):
        return None
    code = str(binding.get("code") or "").strip()
    if not _CODE_RE.match(code):
        return None
    raw_mods = binding.get("modifiers", [])
    if not isinstance(raw_mods, list):
        return None
    mods: list[str] = []
    for mod in raw_mods:
        if not isinstance(mod, str) or mod not in VALID_MODIFIERS:
            return None
        if mod not in mods:
            mods.append(mod)
    mods.sort()
    return {"code": code, "modifiers": mods}


def reserved_binding_reason(binding: Any) -> str:
    norm = normalize_binding(binding)
    if norm is None:
        return "invalid_binding"
    code = norm["code"]
    mods = norm["modifiers"]
    if code in ("Escape", "Tab"):
        return "reserved"
    if not mods and code in RESERVED_BARE_CODES:
        return "reserved"
    has_ctrl_or_meta = "Control" in mods or "Meta" in mods
    if has_ctrl_or_meta and code in RESERVED_CTRL_CODES:
        return "reserved"
    if has_ctrl_or_meta and "Shift" in mods and code in RESERVED_CTRL_SHIFT_CODES:
        return "reserved"
    if "Alt" in mods and code == "F4":
        return "reserved"
    return ""


def validate_plugin_control_manifest(
    plugin_id: str,
    manifest: dict[str, Any] | None,
    *,
    source: str,
    installed_dir: str | Path,
) -> dict[str, Any]:
    """Validate a local plugin manifest's ``human_view.controls`` and load its catalogs.

    Enforces:
    - Trusted local provenance only (``bundled`` or ``installed``; never ``node``).
    - Executable plugins receive no action capability in v1.
    - Required non-empty English strings for both ``label`` and ``description``.
    - Strict ``<plugin_id>.*`` action namespace; no reserved host prefixes or duplicates.
    - Reserved default keys start unbound with a warning rather than binding.
    """
    rejected: list[dict[str, str]] = []
    warnings: list[dict[str, str]] = []
    controls: list[dict[str, Any]] = []

    if not isinstance(plugin_id, str) or not _PLUGIN_ID_RE.fullmatch(plugin_id):
        rejected.append(
            {"plugin_id": str(plugin_id or ""), "action": "", "field": "plugin_id", "reason": "invalid_plugin_id"}
        )
        return {"ok": False, "plugin_id": str(plugin_id or ""), "source": source, "controls": [], "rejected": rejected, "warnings": warnings, "catalogs": {}}

    if source not in ("bundled", "installed"):
        rejected.append(
            {"plugin_id": plugin_id, "action": "", "field": "source", "reason": "unsupported_control_source"}
        )
        return {"ok": False, "plugin_id": plugin_id, "source": source, "controls": [], "rejected": rejected, "warnings": warnings, "catalogs": {}}

    if is_reserved_host_prefix(f"{plugin_id}."):
        rejected.append(
            {"plugin_id": plugin_id, "action": "", "field": "plugin_id", "reason": "reserved_host_namespace"}
        )
        return {"ok": False, "plugin_id": plugin_id, "source": source, "controls": [], "rejected": rejected, "warnings": warnings, "catalogs": {}}

    if not isinstance(manifest, dict):
        return {"ok": True, "plugin_id": plugin_id, "source": source, "controls": [], "rejected": [], "warnings": [], "catalogs": {}}

    human_view = manifest.get("human_view")
    if not isinstance(human_view, dict):
        return {"ok": True, "plugin_id": plugin_id, "source": source, "controls": [], "rejected": [], "warnings": [], "catalogs": {}}

    raw_controls = human_view.get("controls")
    if raw_controls is None:
        return {"ok": True, "plugin_id": plugin_id, "source": source, "controls": [], "rejected": [], "warnings": [], "catalogs": {}}

    if bool(manifest.get("executable")) or bool(manifest.get("entrypoint")):
        rejected.append(
            {"plugin_id": plugin_id, "action": "", "field": "executable", "reason": "executable_plugin_actions_disabled"}
        )
        return {"ok": False, "plugin_id": plugin_id, "source": source, "controls": [], "rejected": rejected, "warnings": warnings, "catalogs": {}}

    if not isinstance(raw_controls, list):
        rejected.append(
            {"plugin_id": plugin_id, "action": "", "field": "controls", "reason": "invalid_controls_list"}
        )
        return {"ok": False, "plugin_id": plugin_id, "source": source, "controls": [], "rejected": rejected, "warnings": warnings, "catalogs": {}}

    declared_locales = human_view.get("locales")
    if not isinstance(declared_locales, list):
        declared_locales = ["en"]
    elif "en" not in declared_locales:
        declared_locales = ["en", *declared_locales]

    catalogs = plugin_locales.load_plugin_locales(
        plugin_id,
        declared_locales,
        source=source,
        installed_dir=installed_dir,
    )
    english = catalogs.get("en") if isinstance(catalogs.get("en"), dict) else {}

    seen_actions: set[str] = set()
    for item in raw_controls:
        if not isinstance(item, dict):
            rejected.append(
                {"plugin_id": plugin_id, "action": "", "field": "control", "reason": "invalid_control_entry"}
            )
            continue
        action = str(item.get("action") or "").strip()
        if not action:
            rejected.append(
                {"plugin_id": plugin_id, "action": "", "field": "action", "reason": "missing_action"}
            )
            continue
        if is_reserved_host_prefix(action):
            rejected.append(
                {"plugin_id": plugin_id, "action": action, "field": "action", "reason": "reserved_host_namespace"}
            )
            continue
        if not action.startswith(f"{plugin_id}."):
            rejected.append(
                {"plugin_id": plugin_id, "action": action, "field": "action", "reason": "foreign_namespace"}
            )
            continue
        if action in seen_actions:
            rejected.append(
                {"plugin_id": plugin_id, "action": action, "field": "action", "reason": "duplicate_action"}
            )
            continue
        context = item.get("context")
        if context not in PLUGIN_ALLOWED_CONTEXTS:
            rejected.append(
                {"plugin_id": plugin_id, "action": action, "field": "context", "reason": "invalid_or_disallowed_context"}
            )
            continue
        input_type = item.get("input_type") or item.get("inputType")
        if input_type not in VALID_INPUT_TYPES:
            rejected.append(
                {"plugin_id": plugin_id, "action": action, "field": "input_type", "reason": "invalid_input_type"}
            )
            continue
        label_key = str(item.get("label") or "").strip()
        desc_key = str(item.get("description") or "").strip()
        if not label_key or not isinstance(english.get(label_key), str) or not english[label_key].strip():
            rejected.append(
                {"plugin_id": plugin_id, "action": action, "field": "label", "reason": "missing_english_label"}
            )
            continue
        if not desc_key or not isinstance(english.get(desc_key), str) or not english[desc_key].strip():
            rejected.append(
                {"plugin_id": plugin_id, "action": action, "field": "description", "reason": "missing_english_description"}
            )
            continue

        default_key = None
        raw_default = item.get("default_key", item.get("defaultKey"))
        if raw_default is not None:
            if reserved_binding_reason(raw_default):
                warnings.append(
                    {"plugin_id": plugin_id, "action": action, "field": "default_key", "reason": "reserved_default_unbound"}
                )
            else:
                default_key = normalize_binding(raw_default)

        default_alt = None
        raw_alt = item.get("default_alternate", item.get("defaultAlternate"))
        if raw_alt is not None:
            if reserved_binding_reason(raw_alt):
                warnings.append(
                    {"plugin_id": plugin_id, "action": action, "field": "default_alternate", "reason": "reserved_default_unbound"}
                )
            else:
                default_alt = normalize_binding(raw_alt)

        seen_actions.add(action)
        controls.append(
            {
                "pluginId": plugin_id,
                "action": action,
                "label": label_key,
                "description": desc_key,
                "context": context,
                "inputType": input_type,
                "repeatable": bool(item.get("repeatable") and input_type == "hold"),
                "defaultKey": default_key,
                "defaultAlternate": default_alt,
            }
        )

    return {
        "ok": len(rejected) == 0,
        "plugin_id": plugin_id,
        "source": source,
        "controls": controls,
        "rejected": rejected,
        "warnings": warnings,
        "catalogs": catalogs,
    }
