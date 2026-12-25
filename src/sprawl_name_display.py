"""Core profile read for a last name or an icon.

One wallet-list account draws every holding and its expiration. One title
account says who owns that name. An empty expiration does not end. This
module does not open, list, sell, rent, or renew. Those instructions belong
to the name plugin.
"""

from __future__ import annotations

import importlib.util
from pathlib import Path

_NAMES = Path(__file__).resolve().parents[2] / "identity" / "sprawl_name_program.py"
_CHAIN = Path(__file__).resolve().parents[2] / "identity" / "sprawl_local_chain.py"


def _load(path: Path, name: str):
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise RuntimeError("name display cannot see the identity tree")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _names():
    return _load(_NAMES, "sprawl_name_program")


def _b58(raw: bytes) -> str:
    return _load(_CHAIN, "sprawl_local_chain").b58encode(raw)


def _text(key: bytes) -> str:
    return key.decode("utf-8")


def holdings(raw: bytes, now: int) -> list[dict]:
    """Last names and icons on one wallet, with the expiration core should draw."""
    rows = []
    for row in _names().read_holdings(raw, now):
        rows.append(
            {
                "kind": "last_name" if row["kind"] == 1 else "icon",
                "key": _text(row["key"]),
                "role": "owner" if row["role"] == 1 else "term",
                "expiration": row["expiration"],
            }
        )
    return rows


def owner(raw: bytes, now: int) -> dict:
    """The wallet that owns one name or icon, and the live rent if there is one."""
    body = _names().read_owner(raw, now)
    term = body["term_wallet"]
    return {
        "kind": "last_name" if body["kind"] == 1 else "icon",
        "owner": _b58(body["owner"]),
        "term_wallet": None if term is None else _b58(term),
        "expiration": body["expiration"],
        "key": _text(body["key"]),
    }


def profile(
    raw: bytes,
    now: int,
    *,
    displayed_last_name: str = "",
    default_last_name: str = "",
) -> dict:
    """Icons still held, and the last name core should draw.

    A term whose date has passed is not drawn. Ownership stays. A last name
    that is not on this wallet list stays, because the registry may still be
    wearing it and this chain account is not that record.
    """
    names = _names()
    ended: set[str] = set()
    owned: set[str] = set()
    for row in names.decode_list(raw):
        item = row["item"]
        if item["kind"] != 1:
            continue
        key = _text(item["key"][: item["key_len"]])
        if row["role"] == 1:
            owned.add(key)
        elif row["role"] == 2 and row["expiration"] <= now:
            ended.add(key)
    drawn = holdings(raw, now)
    shown = str(displayed_last_name or "")
    if not shown or (shown in ended and shown not in owned):
        shown = str(default_last_name or "")
    return {
        "last_name": shown,
        "logo_icons": [row for row in drawn if row["kind"] == "icon"],
        "holdings": drawn,
    }


def chain_module():
    """The local chain reader. A profile uses it to fetch one account."""
    return _load(_CHAIN, "sprawl_local_chain")


def from_list(
    raw: bytes | None,
    now: int,
    *,
    displayed_last_name: str = "",
    default_last_name: str = "",
) -> dict:
    """Draw one wallet list. A missing account keeps the worn name and draws no icon."""
    missing = raw is None
    body = _names().encode_list([]) if missing else raw
    drawn = profile(
        body,
        now,
        displayed_last_name=displayed_last_name,
        default_last_name=default_last_name,
    )
    drawn["account_missing"] = missing
    return drawn
