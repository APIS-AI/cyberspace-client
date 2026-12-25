"""Registry appearance and optional pay-wallet holdings."""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path
from types import SimpleNamespace
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from sprawl_agent_command_executor import SprawlAgentCommandExecutor
from sprawl_light_client_runtime import SprawlLightClientRuntime


def _load(path: Path, name: str):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    assert spec is not None and spec.loader is not None
    spec.loader.exec_module(module)
    return module


_IDENTITY = Path(__file__).resolve().parents[2] / "identity"
CHAIN = _load(_IDENTITY / "sprawl_local_chain.py", "holdings_chain")
NAMES = _load(_IDENTITY / "sprawl_name_program.py", "holdings_names")


def _config(tmp_path: Path, chain: str) -> Path:
    path = tmp_path / "config.toml"
    path.write_text(
        "\n".join(
            [
                "[client]",
                'display_name = "Ada Lovelace"',
                'identity_kind = "human"',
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
                chain,
            ]
        ),
        encoding="utf-8",
    )
    return path


def _session(runtime: SprawlLightClientRuntime) -> None:
    now = "2026-11-29T00:00:00+00:00"
    with runtime._connect(runtime.paths.state_db) as conn:
        conn.execute(
            """
            INSERT INTO client_sessions (
                local_session_id, node_url, identity_id, login_id, session_token,
                participant_id, display_name, identity_kind, status, connected_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                "local-1",
                "http://127.0.0.1:9",
                "id-self",
                "login-1",
                "tok",
                "part-1",
                "Ada Lovelace",
                "human",
                "active",
                now,
                now,
            ),
        )
        conn.commit()


def _icon_list() -> bytes:
    icon = NAMES.parse_item(NAMES.KIND_ICON, "\u2605".encode())
    _title, rows, _payment = NAMES.apply_open(
        icon,
        bytes([9]) * 32,
        bytes([4]) * 32,
        fee_ready=True,
        payer_signed=True,
        signatures=1,
        title_exists=False,
        rows=[],
    )
    return NAMES.encode_list(rows)


def _ended_term() -> bytes:
    item = NAMES.parse_item(NAMES.KIND_LAST_NAME, b"Nova")
    title, owner_rows, _payment = NAMES.apply_open(
        item,
        bytes([1]) * 32,
        bytes([4]) * 32,
        fee_ready=True,
        payer_signed=True,
        signatures=1,
        title_exists=False,
        rows=[],
    )
    title = NAMES.apply_list(
        title,
        item,
        bytes([1]) * 32,
        owner_signed=True,
        sale_price=0,
        rent_price=1000,
        rent_term_seconds=10,
    )
    _title, _owner_rows, renter_rows, _payment = NAMES.apply_rent(
        title,
        item,
        bytes([9]) * 32,
        bytes([1]) * 32,
        bytes([4]) * 32,
        fee_ready=True,
        renter_signed=True,
        signatures=1,
        principal=1000,
        now=0,
        owner_rows=owner_rows,
        renter_rows=[],
    )
    return NAMES.encode_list(renter_rows)


def test_name_holdings_is_resident_and_does_not_join() -> None:
    assert "name_holdings" in SprawlAgentCommandExecutor.HANDLED_COMMANDS
    assert "name_holdings" not in SprawlAgentCommandExecutor.ADMIN_COMMANDS
    assert "name_holdings" in SprawlAgentCommandExecutor.RESIDENT_COMMANDS
    joined: list[str] = []
    seen: list[bool] = []

    def name_holdings() -> dict[str, Any]:
        seen.append(True)
        return {"configured": False, "logo_icons": []}

    result = SprawlAgentCommandExecutor(
        SimpleNamespace(name_holdings=name_holdings, join_room=lambda room: joined.append(room))
    ).execute("name_holdings", {})
    assert joined == []
    assert seen == [True]
    assert result["logo_icons"] == []


def test_no_chain_config_does_not_read_an_account(tmp_path: Path) -> None:
    runtime = SprawlLightClientRuntime.from_config(_config(tmp_path, ""))
    try:
        _session(runtime)

        def _boom(*_args, **_kwargs):
            raise AssertionError("account read")

        runtime._name_display = _boom  # type: ignore[method-assign]
        drawn = runtime.name_holdings()
        assert drawn["configured"] is False
        assert drawn["reason"] == "unconfigured"
        assert drawn["logo_icons"] == []
    finally:
        runtime.close()


def test_a_public_chain_is_not_read(tmp_path: Path) -> None:
    block = "\n".join(
        [
            "[chain]",
            'endpoint = "https://api.mainnet-beta.solana.com"',
            'name_program = "11111111111111111111111111111111"',
            "",
        ]
    )
    runtime = SprawlLightClientRuntime.from_config(_config(tmp_path, block))
    try:
        _session(runtime)
        drawn = runtime.name_holdings()
        assert drawn["configured"] is False
        assert drawn["reason"] == "not_loopback"
        assert drawn["logo_icons"] == []
    finally:
        runtime.close()


def test_the_pay_wallet_list_draws_an_icon_and_drops_an_ended_term(tmp_path: Path) -> None:
    program = CHAIN.b58encode(bytes(range(32)))
    wallet = CHAIN.b58encode(bytes([9]) * 32)
    block = "\n".join(
        [
            "[chain]",
            'endpoint = "http://127.0.0.1:8899"',
            f'name_program = "{program}"',
            "",
        ]
    )
    runtime = SprawlLightClientRuntime.from_config(_config(tmp_path, block))
    try:
        _session(runtime)
        runtime._active_session = lambda: {  # type: ignore[method-assign]
            "default_last_name": "Smith",
            "available_last_names": [{"last_name": "Nova", "is_displayed": True}],
        }
        runtime._role_wallet_record = lambda name, role: {"address": wallet}  # type: ignore[method-assign]
        seen: dict[str, Any] = {}
        lists = {"raw": _icon_list()}

        class Reader:
            LocalChainError = CHAIN.LocalChainError

            def require_loopback(self, url: str) -> str:
                return CHAIN.require_loopback(url)

            def pubkey(self, text: str) -> bytes:
                return CHAIN.pubkey(text)

            def name_list_address(self, program_id: bytes, holder: bytes):
                return CHAIN.name_list_address(program_id, holder)

            def account_data(self, url: str, account: bytes) -> bytes:
                seen["url"] = url
                seen["account"] = account
                return lists["raw"]

        reader = Reader()
        runtime._name_display = lambda: SimpleNamespace(  # type: ignore[method-assign]
            chain_module=lambda: reader,
            from_list=__import__("sprawl_name_display", fromlist=["from_list"]).from_list,
        )
        drawn = runtime.name_holdings()
        assert seen["url"] == "http://127.0.0.1:8899"
        assert seen["account"] == CHAIN.name_list_address(CHAIN.pubkey(program), CHAIN.pubkey(wallet))[0]
        assert drawn["configured"] is True
        assert drawn["reachable"] is True
        assert drawn["account_missing"] is False
        assert drawn["logo_icons"] == [
            {"kind": "icon", "key": "\u2605", "role": "owner", "expiration": None}
        ]
        assert drawn["last_name"] == "Nova"

        lists["raw"] = _ended_term()
        ended = runtime.name_holdings()
        assert ended["last_name"] == "Smith"
        assert ended["logo_icons"] == []

        def down(url: str, account: bytes) -> bytes:
            del url, account
            raise CHAIN.LocalChainError("validator_unreachable")

        reader.account_data = down  # type: ignore[method-assign]
        quiet = runtime.name_holdings()
        assert quiet["reachable"] is False
        assert quiet["reason"] == "validator_unreachable"
        assert quiet["logo_icons"] == []
        assert quiet["last_name"] == "Nova"
    finally:
        runtime.close()


def test_registry_appearance_without_wallet(tmp_path: Path) -> None:
    runtime = SprawlLightClientRuntime.from_config(_config(tmp_path, ""))
    try:
        _session(runtime)
        def identity(uid):
            assert uid == "id-self"
            badge = {"badge_id": "crown", "badge_key": "royal", "glyph": "👑", "status": "active"}
            return {
                "default_last_name": "Kernel", "authoritative_display_name": "👑 Test APIS",
                "available_last_names": [{"last_name": "Kernel"}, {"last_name": "APIS", "is_displayed": True}],
                "active_badge_id": "crown",
                "badges": [{"status": "active", "badge": badge}, {"status": "revoked", "badge": badge}],
            }
        runtime.lookup_registry_identity = identity
        result = SprawlAgentCommandExecutor(runtime).execute("name_holdings", {})
        assert result["source"] == "registry"
        assert result["wallet"]["reason"] == "unconfigured"
        assert result["last_name"] == "APIS"
        assert result["available_badges"][0]["is_displayed"]
        assert [row["key"] for row in result["holdings"]] == ["Kernel", "APIS", "👑"]
    finally:
        runtime.close()
