from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

import sprawl_name_display as display

_IDENTITY = Path(__file__).resolve().parents[2] / "identity" / "sprawl_name_program.py"


def _names():
    spec = importlib.util.spec_from_file_location("sprawl_name_program", _IDENTITY)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_core_reads_apis_and_does_not_sell_it() -> None:
    names = _names()
    apis = names.parse_item(names.KIND_LAST_NAME, b"APIS")
    us = bytes([1]) * 32
    title, rows, _payment = names.apply_open(
        apis,
        us,
        bytes([4]) * 32,
        fee_ready=True,
        payer_signed=True,
        signatures=1,
        title_exists=False,
        rows=[],
    )
    shown = display.holdings(names.encode_list(rows), 0)
    assert shown == [{"kind": "last_name", "key": "APIS", "role": "owner", "expiration": None}]
    who = display.owner(names.encode_title(title), 0)
    assert who["key"] == "APIS"
    assert who["owner"]
    assert who["term_wallet"] is None
    assert who["expiration"] is None
    source = Path(display.__file__).read_text()
    assert "apply_buy" not in source
    assert "apply_rent" not in source
    assert "encode_open" not in source


def test_core_draws_an_icon_and_drops_an_ended_last_name_term() -> None:
    names = _names()
    fee = bytes([4]) * 32
    owner_wallet = bytes([1]) * 32
    renter_wallet = bytes([2]) * 32
    icon = names.parse_item(names.KIND_ICON, "\u2605".encode())
    _title, icon_rows, _payment = names.apply_open(
        icon,
        owner_wallet,
        fee,
        fee_ready=True,
        payer_signed=True,
        signatures=1,
        title_exists=False,
        rows=[],
    )
    drawn = display.profile(
        names.encode_list(icon_rows),
        0,
        displayed_last_name="Nova",
        default_last_name="Smith",
    )
    assert drawn["logo_icons"] == [
        {"kind": "icon", "key": "\u2605", "role": "owner", "expiration": None}
    ]
    assert drawn["last_name"] == "Nova"

    item = names.parse_item(names.KIND_LAST_NAME, b"Nova")
    title, owner_rows, _payment = names.apply_open(
        item,
        owner_wallet,
        fee,
        fee_ready=True,
        payer_signed=True,
        signatures=1,
        title_exists=False,
        rows=[],
    )
    title = names.apply_list(
        title,
        item,
        owner_wallet,
        owner_signed=True,
        sale_price=0,
        rent_price=1000,
        rent_term_seconds=10,
    )
    _title, owner_rows, renter_rows, _payment = names.apply_rent(
        title,
        item,
        renter_wallet,
        owner_wallet,
        fee,
        fee_ready=True,
        renter_signed=True,
        signatures=1,
        principal=1000,
        now=0,
        owner_rows=owner_rows,
        renter_rows=[],
    )
    ended = display.profile(
        names.encode_list(renter_rows),
        10,
        displayed_last_name="Nova",
        default_last_name="Smith",
    )
    assert ended["last_name"] == "Smith"
    assert ended["logo_icons"] == []
    assert display.holdings(names.encode_list(renter_rows), 10) == []
    kept = display.profile(
        names.encode_list(owner_rows),
        10,
        displayed_last_name="Nova",
        default_last_name="Smith",
    )
    assert kept["last_name"] == "Nova"
    absent = display.profile(
        names.encode_list([]),
        0,
        displayed_last_name="APIS",
        default_last_name="Smith",
    )
    assert absent["last_name"] == "APIS"
    missing = display.from_list(
        None,
        0,
        displayed_last_name="Nova",
        default_last_name="Smith",
    )
    assert missing["account_missing"] is True
    assert missing["last_name"] == "Nova"
    assert missing["logo_icons"] == []
    source = Path(display.__file__).read_text(encoding="utf-8")
    assert "send_raw" not in source
    assert "sendTransaction" not in source
