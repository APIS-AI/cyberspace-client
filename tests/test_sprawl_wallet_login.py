"""A human wallet login sets a cookie and does not store the secret."""
from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import Mock


from client_test_support import client_at
from sprawl_light_client_api import create_app
from sprawl_light_client_runtime import SprawlLightClientRuntime
from sprawl_local_auth import HUMAN_COOKIE
from sprawl_recovery_phrase import derive_wallet_private_key_v1
from sprawl_solana_wallet import export_wallet_document, generate_wallet, open_wallet_document, unwrap_wallet_secrets, wallet_from_private_key


def _app(tmp_path: Path):
    config = tmp_path / "config.toml"
    config.write_text('[client]\ndisplay_name = "Human Desk"\n', encoding="utf-8")
    runtime = Mock()
    runtime.config_path = config
    runtime.get_status.return_value = {"connected": False}
    app = create_app(config, runtime=runtime)
    return app, runtime


def _allow_surname(runtime, display: str = "Lovelace") -> None:
    runtime.search_registry_surnames.return_value = {
        "items": [{
            "surname_display": display,
            "surname_key": display.casefold(),
            "status": "active",
            "availability_mode": "public",
        }],
        "count": 1,
    }


def test_creating_wallets_keeps_secrets_out_of_the_account_file(tmp_path: Path) -> None:
    app, runtime = _app(tmp_path)
    _allow_surname(runtime)
    identity = generate_wallet()
    pay = generate_wallet()
    public = generate_wallet()
    identity["recovery_phrase"] = "alpha beta gamma delta epsilon"
    runtime.create_login_wallets.return_value = {
        "canonical_name": "Ada Lovelace",
        "identity": identity,
        "pay": {"address": pay["address"], "secret": pay["secret"]},
        "public": {"address": public["address"], "secret": public["secret"]},
    }
    with client_at(app) as client:
        created = client.post(
            "/account/wallet/create",
            json={"first_name": "Ada", "surname": "lovelace", "key_password": "correct horse"},
        )
        assert created.status_code == 200
        runtime.create_login_wallets.assert_called_once_with("Ada Lovelace", password="correct horse")
        assert created.json()["identity"]["secret"] == identity["secret"]
        assert HUMAN_COOKIE in created.cookies
        store = json.loads((tmp_path / "human_accounts.json").read_text(encoding="utf-8"))
        text = json.dumps(store)
        assert identity["secret"] not in text
        assert pay["secret"] not in text
        assert public["secret"] not in text
        assert identity["recovery_phrase"] not in text
        wallets = store["accounts"][0]["wallets"]
        assert wallets["identity"] == identity["address"]
        assert wallets["pay"] == pay["address"]
        assert wallets["public"] == public["address"]
        assert store["accounts"][0]["key_on_client"] is True
        assert store["accounts"][0]["login"] == "solana"
        session = client.get("/account/session")
        assert session.json()["key_on_client"] is True
        assert session.json()["wallets"] == wallets
        runtime.adopt_solana_login_key.return_value = {
            "canonical_name": "Ada Lovelace",
            "address": identity["address"],
            "public_key": identity["public_key"],
        }
        logged = client.post(
            "/account/wallet/login",
            json={"first_name": "Ada", "surname": "Lovelace", "secret": identity["secret"]},
        )
        assert logged.status_code == 200
        assert identity["secret"] not in logged.text
        store = json.loads((tmp_path / "human_accounts.json").read_text(encoding="utf-8"))
        assert store["accounts"][0]["wallets"]["pay"] == pay["address"]
        refused = client.post(
            "/account/login",
            json={"first_name": "Ada", "surname": "Lovelace", "password": "password1"},
        )
        assert refused.status_code == 401
        runtime.connect.assert_not_called()


def test_a_browser_wallet_gets_a_cookie_only_after_the_node_signature(tmp_path: Path) -> None:
    app, runtime = _app(tmp_path)
    _allow_surname(runtime)
    wallet = generate_wallet()
    runtime.begin_wallet_login.return_value = {
        "phase": "bind",
        "bind_id": "bind-1",
        "message": "cyberspace-wallet-bind-v1\nAda Lovelace\naddress\nnonce",
        "address": wallet["address"],
        "canonical_name": "Ada Lovelace",
    }
    runtime.complete_wallet_login.side_effect = [
        {
            "phase": "sign",
            "login_id": "login-1",
            "challenge": "node-challenge",
            "address": wallet["address"],
            "canonical_name": "Ada Lovelace",
        },
        {
            "phase": "done",
            "canonical_name": "Ada Lovelace",
            "address": wallet["address"],
            "status": {"connected": True, "session": {"display_name": "Ada Lovelace"}},
        },
    ]
    with client_at(app) as client:
        started = client.post(
            "/account/wallet/browser/start",
            json={"first_name": "Ada", "surname": "Lovelace", "public_key": wallet["address"]},
        )
        assert started.status_code == 200
        assert started.json()["phase"] == "bind"
        assert HUMAN_COOKIE not in started.cookies
        signing = client.post(
            "/account/wallet/browser/finish",
            json={
                "first_name": "Ada",
                "surname": "Lovelace",
                "public_key": wallet["address"],
                "signature": "bind-signature",
                "bind_id": "bind-1",
            },
        )
        assert signing.status_code == 200
        assert signing.json()["phase"] == "sign"
        assert HUMAN_COOKIE not in signing.cookies
        finished = client.post(
            "/account/wallet/browser/finish",
            json={
                "first_name": "Ada",
                "surname": "Lovelace",
                "public_key": wallet["address"],
                "signature": "login-signature",
                "login_id": "login-1",
            },
        )
        assert finished.status_code == 200
        assert finished.json()["phase"] == "done"
        assert HUMAN_COOKIE in finished.cookies
        session = client.get("/account/session")
        assert session.json()["logged_in"] is True
        assert session.json()["key_on_client"] is False
        runtime.connect.assert_not_called()


def test_a_different_registry_wallet_is_refused(tmp_path: Path) -> None:
    app, runtime = _app(tmp_path)
    _allow_surname(runtime)
    runtime.adopt_solana_login_key.side_effect = RuntimeError("registry_key_mismatch")
    with client_at(app) as client:
        refused = client.post(
            "/account/wallet/login",
            json={"first_name": "Ada", "surname": "Lovelace", "secret": "not-the-key"},
        )
        assert refused.status_code == 409
        assert refused.json()["detail"]["code"] == "registry_key_mismatch"
        assert "different wallet" in refused.json()["detail"]["hint"]


def test_a_made_up_last_name_is_refused(tmp_path: Path) -> None:
    app, runtime = _app(tmp_path)
    _allow_surname(runtime)
    with client_at(app) as client:
        refused = client.post(
            "/account/wallet/create",
            json={"first_name": "Ada", "surname": "NotASurname"},
        )
        assert refused.status_code == 400
        assert refused.json()["detail"]["code"] == "surname_not_in_catalog"
        assert refused.json()["detail"]["hint"] == "Choose a last name from the list."
        runtime.create_login_wallets.assert_not_called()


def test_saved_login_list_names_the_stored_key(tmp_path: Path) -> None:
    from sprawl_light_client_runtime import SprawlLightClientRuntime

    config = tmp_path / "config.toml"
    config.write_text(
        "\n".join([
            "[client]",
            'display_name = "Chad APIS"',
            'identity_kind = "human"',
            "[node]",
            'endpoint = "http://127.0.0.1:9"',
            "[registry]",
            'endpoint = "http://127.0.0.1:9"',
            "[storage]",
            'client_home = "."',
            'state_db = "state/client.sqlite"',
        ]),
        encoding="utf-8",
    )
    runtime = SprawlLightClientRuntime.from_config(config)
    runtime.ensure_local_identity_key("Chad APIS")
    runtime.ensure_local_identity_key("Chad Zero")
    items = runtime.list_saved_login_wallets()
    names = [item["canonical_name"] for item in items]
    assert names == ["Chad APIS", "Chad Zero"]
    chad = items[0]
    assert chad["selected"] is True
    assert chad["encrypted"] is False
    assert chad["address"]
    assert "secret" not in chad
    dumped = json.dumps(items)
    assert "BEGIN" not in dumped
    assert "PRIVATE" not in dumped


def test_a_saved_login_lists_the_name_and_skips_the_secret(tmp_path: Path) -> None:
    app, runtime = _app(tmp_path)
    runtime.list_saved_login_wallets.return_value = [
        {
            "canonical_name": "Chad APIS",
            "address": "opAfjn7zshC1xxxxxxxxxxxxxxxxxxxxwxyz",
            "encrypted": False,
            "selected": True,
        }
    ]
    runtime.lookup_registry_identity_by_name.return_value = {
        "canonical_name_display": "Chad APIS",
        "current_key_id": "key",
    }
    runtime.open_saved_login_wallet.return_value = {
        "canonical_name": "Chad APIS",
        "address": "opAfjn7zshC1xxxxxxxxxxxxxxxxxxxxwxyz",
        "public_key": "public",
    }
    with client_at(app) as client:
        listed = client.get("/account/wallet/saved")
        assert listed.status_code == 200, listed.text
        assert listed.json()["items"][0]["canonical_name"] == "Chad APIS"
        logged = client.post(
            "/account/wallet/saved/login",
            json={"first_name": "Chad", "surname": "APIS", "key_password": "correct horse"},
        )
        assert logged.status_code == 200, logged.text
        assert logged.json()["canonical_name"] == "Chad APIS"
        assert "public_key" not in logged.json()
        assert HUMAN_COOKIE in logged.cookies
        runtime.open_saved_login_wallet.assert_called_once_with("Chad APIS", password="correct horse")
        runtime.adopt_solana_login_key.assert_not_called()
        store = json.loads((tmp_path / "human_accounts.json").read_text(encoding="utf-8"))
        assert "public" not in json.dumps(store)
        runtime.connect.return_value = {"connected": True, "session": {"display_name": "Chad APIS"}}
        connected = client.post(
            "/agent/command",
            json={"command": "connect", "payload": {"passphrase": "correct horse"}},
        )
        assert connected.status_code == 200, connected.text
        runtime.connect.assert_called_once_with(
            display_name="Chad APIS",
            identity_kind="human",
            node_endpoint=None,
            passphrase="correct horse",
            recovery_phrase=None,
            resume_after_disconnect=True,
        )
        denied = client.post(
            "/agent/command",
            json={"command": "connect", "payload": {"recovery_phrase": "alpha beta"}},
        )
        assert denied.status_code == 403


def test_saved_login_inventory_is_loopback_only(tmp_path: Path) -> None:
    app, runtime = _app(tmp_path)
    runtime.list_saved_login_wallets.return_value = [
        {"canonical_name": "Chad APIS", "address": "opAfjn7zshC1xxxxxxxxxxxxxxxxxxxxwxyz"},
    ]
    with client_at(app, "203.0.113.4") as remote:
        denied = remote.get("/account/wallet/saved")
        assert denied.status_code == 403, denied.text
    with client_at(app) as local:
        allowed = local.get("/account/wallet/saved")
        assert allowed.status_code == 200, allowed.text


def test_login_types_a_custom_last_name(tmp_path: Path) -> None:
    app, runtime = _app(tmp_path)
    runtime.lookup_registry_identity_by_name.return_value = {
        "canonical_name_display": "Ada Custom",
        "current_key_id": "key",
    }
    runtime.adopt_solana_login_key.return_value = {
        "canonical_name": "Ada Custom",
        "address": "addr",
        "public_key": "pub",
    }
    with client_at(app) as client:
        logged = client.post(
            "/account/wallet/login",
            json={"first_name": "ada", "surname": "custom", "secret": "secret"},
        )
        assert logged.status_code == 200, logged.text
        runtime.search_registry_surnames.assert_not_called()
        runtime.adopt_solana_login_key.assert_called_once_with("Ada Custom", "secret")


def test_browser_sign_in_types_a_custom_last_name(tmp_path: Path) -> None:
    app, runtime = _app(tmp_path)
    runtime.lookup_registry_identity_by_name.return_value = {
        "canonical_name_display": "Ada Custom",
    }
    runtime.begin_wallet_login.return_value = {
        "phase": "sign",
        "login_id": "login-1",
        "challenge": "node-challenge",
        "address": "addr",
        "canonical_name": "Ada Custom",
    }
    with client_at(app) as client:
        started = client.post(
            "/account/wallet/browser/start",
            json={"first_name": "Ada", "surname": "Custom", "public_key": "addr"},
        )
        assert started.status_code == 200, started.text
        runtime.search_registry_surnames.assert_not_called()
        runtime.begin_wallet_login.assert_called_once_with("Ada Custom", "addr")


def test_a_reserved_catalog_surname_is_accepted(tmp_path: Path) -> None:
    app, runtime = _app(tmp_path)
    runtime.search_registry_surnames.return_value = {
        "items": [{
            "surname_display": "APIS",
            "surname_key": "apis",
            "status": "active",
            "availability_mode": "reserved",
        }],
        "count": 1,
    }
    identity = generate_wallet()
    pay = generate_wallet()
    public = generate_wallet()
    runtime.create_login_wallets.return_value = {
        "canonical_name": "Chad APIS",
        "identity": identity,
        "pay": {"address": pay["address"], "secret": pay["secret"]},
        "public": {"address": public["address"], "secret": public["secret"]},
    }
    with client_at(app) as client:
        created = client.post(
            "/account/wallet/create",
            json={"first_name": "Chad", "surname": "APIS", "key_password": "correct horse"},
        )
        assert created.status_code == 200, created.text
        runtime.create_login_wallets.assert_called_once_with("Chad APIS", password="correct horse")
        runtime.search_registry_surnames.assert_called_once_with(
            query="APIS",
            limit=100,
            public_only=False,
            availability="public,reserved",
        )


class _WalletMint:
    def __init__(self) -> None:
        self.calls = 0

    def wallet_from_private_key(self, _private_key: str) -> dict[str, str]:
        return {"address": "identity-address", "public_key": "identity-public", "secret": "identity-secret"}

    def generate_wallet(self) -> dict[str, str]:
        self.calls += 1
        return {
            "address": f"address-{self.calls}",
            "public_key": f"public-{self.calls}",
            "secret": f"secret-{self.calls}",
        }


def _wallet_client() -> tuple[SprawlLightClientRuntime, dict[str, object]]:
    client = object.__new__(SprawlLightClientRuntime)
    seen: dict[str, object] = {}
    client._require_canonical_identity_name = lambda name: name  # type: ignore[method-assign]
    client.ensure_local_identity_key = lambda name: {"public_key": "local"}  # type: ignore[method-assign]
    client._load_private_key = lambda _record: "private"  # type: ignore[method-assign]
    mint = _WalletMint()
    client._solana = lambda: mint  # type: ignore[method-assign]

    def register(**kwargs: object) -> dict[str, str]:
        seen["register"] = kwargs
        return {}

    def claim(**kwargs: object) -> dict[str, str]:
        seen["claim"] = kwargs
        return {}

    client.register_identity_with_registry = register  # type: ignore[method-assign]
    client.claim_registry_identity_key = claim  # type: ignore[method-assign]

    def store(name: str, role: str, wallet: dict[str, str]) -> dict[str, str]:
        seen.setdefault("stored", []).append((name, role, wallet["secret"]))  # type: ignore[union-attr]
        return {"role": role, "address": wallet["address"]}

    client._store_role_wallet = store  # type: ignore[method-assign]
    return client, seen


def test_a_keyless_reserved_identity_claims_its_first_wallet() -> None:
    client, seen = _wallet_client()
    client.lookup_registry_identity_by_name = lambda _name: {  # type: ignore[method-assign]
        "identity_id": "chad-id",
        "current_key_id": None,
    }
    try:
        client.create_login_wallets("Chad APIS")
    except RuntimeError as exc:
        assert str(exc) == "claim_token_required"
    else:
        raise AssertionError("expected claim_token_required")
    assert seen == {}
    created = client.create_login_wallets("Chad APIS", claim_token="test-secret")
    assert created["canonical_name"] == "Chad APIS"
    assert created["identity"]["secret"] == "identity-secret"
    assert created["pay"]["secret"] == "secret-1"
    assert created["public"]["secret"] == "secret-2"
    assert seen["claim"] == {
        "identity_id": "chad-id",
        "canonical_name_display": "Chad APIS",
        "claim_token": "test-secret",
        "passphrase": None,
        "public_key": "identity-public",
        "key_type": "ed25519",
    }
    assert seen["stored"] == [
        ("Chad APIS", "pay", "secret-1"),
        ("Chad APIS", "public", "secret-2"),
    ]
    assert "register" not in seen


def test_a_reserved_identity_with_a_key_is_not_claimed_again() -> None:
    client, seen = _wallet_client()
    client.lookup_registry_identity_by_name = lambda _name: {  # type: ignore[method-assign]
        "identity_id": "chad-id",
        "current_key_id": "already",
    }
    try:
        client.create_login_wallets("Chad APIS")
    except RuntimeError as exc:
        assert str(exc) == "identity_already_exists"
    else:
        raise AssertionError("expected identity_already_exists")
    assert seen == {}


def test_a_typed_last_name_is_checked_without_listing_the_catalog() -> None:
    client = object.__new__(SprawlLightClientRuntime)
    seen: list[str] = []
    catalog = {
        "apis": {"surname_display": "APIS", "surname_key": "apis", "status": "active", "availability_mode": "reserved"},
        "nova": {"surname_display": "Nova", "surname_key": "nova", "status": "active", "availability_mode": "public"},
    }

    def request(_method: str, path: str) -> dict[str, str]:
        seen.append(path)
        if path == "/surnames":
            raise AssertionError("the catalog was listed")
        key = path.rsplit("/", 1)[-1]
        if key not in catalog:
            raise RuntimeError("surname_not_found")
        return catalog[key]

    client._registry_request = request  # type: ignore[method-assign]
    assert client.search_registry_surnames(limit=20)["items"] == []
    assert seen == []
    reserved = client.search_registry_surnames(query="APIS", availability="public,reserved", public_only=False)
    assert [item["surname_display"] for item in reserved["items"]] == ["APIS"]
    assert client.search_registry_surnames(query="APIS")["items"] == []
    nova = client.search_registry_surnames(query="Nova")
    assert [item["surname_display"] for item in nova["items"]] == ["Nova"]
    assert "/surnames" not in seen
    assert seen == ["/surnames/apis", "/surnames/apis", "/surnames/nova"]


def test_available_last_names_are_listed_for_a_new_account() -> None:
    client = object.__new__(SprawlLightClientRuntime)
    seen: list[str] = []

    def request(_method: str, path: str) -> dict[str, object]:
        seen.append(path)
        if path != "/surnames/available":
            raise AssertionError(path)
        return {
            "items": [
                {"surname_display": "Nova", "surname_key": "nova"},
                {"surname_display": "Genesis", "surname_key": "genesis"},
                {"surname_display": "Bad Name", "surname_key": "bad"},
            ],
            "count": 3,
        }

    client._registry_request = request  # type: ignore[method-assign]
    found = client.list_available_registry_surnames()
    assert found["items"] == [
        {"surname_display": "Nova", "surname_key": "nova"},
        {"surname_display": "Genesis", "surname_key": "genesis"},
    ]
    assert found["count"] == 2
    assert seen == ["/surnames/available"]


def _client_home(root: Path) -> Path:
    root.mkdir()
    (root / "config.toml").write_text(
        '[client]\ndisplay_name = "Ada Lovelace"\n[storage]\nclient_home = "."\n',
        encoding="utf-8",
    )
    return root / "config.toml"


def test_pay_and_public_keys_stay_on_the_client_and_export(tmp_path: Path) -> None:
    runtime = SprawlLightClientRuntime.from_config(_client_home(tmp_path / "one"))

    def missing(_name: str) -> dict[str, str]:
        raise RuntimeError("identity_not_found")

    runtime.lookup_registry_identity_by_name = missing  # type: ignore[method-assign]
    runtime.register_identity_with_registry = lambda **_kwargs: {"identity_id": "ada"}  # type: ignore[method-assign]
    created = runtime.create_login_wallets("Ada Lovelace")
    state = (tmp_path / "one" / "state" / "client.sqlite").read_bytes()
    assert created["pay"]["secret"].encode() not in state
    assert created["public"]["secret"].encode() not in state
    assert created["identity"]["secret"].encode() not in state
    again = runtime.ensure_role_wallets("Ada Lovelace")
    assert again["created"] == []
    assert again["pay"] == created["pay"]["address"]
    assert again["public"] == created["public"]["address"]
    try:
        runtime._store_role_wallet("Ada Lovelace", "pay", generate_wallet())
    except RuntimeError as exc:
        assert str(exc) == "wallet_role_already_set"
    else:
        raise AssertionError("expected wallet_role_already_set")
    document = runtime.export_wallets("Ada Lovelace", "correct horse")
    assert created["identity"]["secret"] not in document
    assert created["pay"]["secret"] not in document
    assert created["public"]["secret"] not in document
    try:
        runtime.export_wallets("Ada Lovelace", "short")
    except RuntimeError as exc:
        assert str(exc) == "wallet_export_password_invalid"
    else:
        raise AssertionError("expected wallet_export_password_invalid")

    other = SprawlLightClientRuntime.from_config(_client_home(tmp_path / "two"))

    def same_key(_name: str) -> dict[str, object]:
        return {
            "identity_id": "ada",
            "current_key_id": "key",
            "current_key": {"public_key": created["identity"]["public_key"]},
        }

    other.lookup_registry_identity_by_name = same_key  # type: ignore[method-assign]
    other.register_identity_with_registry = lambda **_kwargs: (_ for _ in ()).throw(AssertionError("register"))  # type: ignore[method-assign]
    other.claim_registry_identity_key = lambda **_kwargs: (_ for _ in ()).throw(AssertionError("claim"))  # type: ignore[method-assign]
    imported = other.import_wallets(document, "correct horse")
    assert imported == {
        "canonical_name": "Ada Lovelace",
        "identity": created["identity"]["address"],
        "pay": created["pay"]["address"],
        "public": created["public"]["address"],
    }
    assert other.import_wallets(document, "correct horse")["pay"] == imported["pay"]
    try:
        other.import_wallets(document, "wrong password here")
    except RuntimeError as exc:
        assert str(exc) == "wallet_export_password_mismatch"
    else:
        raise AssertionError("expected wallet_export_password_mismatch")

    occupied = SprawlLightClientRuntime.from_config(_client_home(tmp_path / "three"))
    occupied._store_role_wallet("Ada Lovelace", "pay", generate_wallet())
    try:
        occupied.import_wallets(document, "correct horse")
    except RuntimeError as exc:
        assert str(exc) == "wallet_role_already_set"
    else:
        raise AssertionError("expected wallet_role_already_set")


def test_export_returns_the_sealed_file_and_import_keeps_the_secret_out(tmp_path: Path) -> None:
    app, runtime = _app(tmp_path)
    _allow_surname(runtime)
    identity = generate_wallet()
    pay = generate_wallet()
    public = generate_wallet()
    runtime.create_login_wallets.return_value = {
        "canonical_name": "Ada Lovelace",
        "identity": identity,
        "pay": {"address": pay["address"], "secret": pay["secret"]},
        "public": {"address": public["address"], "secret": public["secret"]},
    }
    sealed = export_wallet_document(
        {
            "canonical_name": "Ada Lovelace",
            "wallets": {"identity": identity, "pay": pay, "public": public},
        },
        "correct horse",
    )
    runtime.export_wallets.return_value = sealed
    runtime.import_wallets.return_value = {
        "canonical_name": "Ada Lovelace",
        "identity": identity["address"],
        "pay": pay["address"],
        "public": public["address"],
    }
    with client_at(app) as client:
        created = client.post("/account/wallet/create", json={"first_name": "Ada", "surname": "Lovelace", "key_password": "correct horse"})
        assert created.status_code == 200
        exported = client.post("/account/wallet/export", json={"password": "correct horse"})
        assert exported.status_code == 200
        body = exported.json()
        assert body["filename"] == "cyberspace-wallets.json"
        assert body["document"] == sealed
        assert identity["secret"] not in exported.text
        assert pay["secret"] not in exported.text
        runtime.export_wallets.assert_called_once_with("Ada Lovelace", "correct horse")
    with client_at(app) as outsider:
        refused = outsider.post("/account/wallet/export", json={"password": "correct horse"})
        assert refused.status_code == 401
    with client_at(app) as importer:
        imported = importer.post(
            "/account/wallet/import",
            json={"password": "correct horse", "document": sealed},
        )
        assert imported.status_code == 200
        assert identity["secret"] not in imported.text
        assert pay["secret"] not in imported.text
        assert public["secret"] not in imported.text
        assert HUMAN_COOKIE in imported.cookies
        store = json.loads((tmp_path / "human_accounts.json").read_text(encoding="utf-8"))
        text = json.dumps(store)
        assert identity["secret"] not in text
        assert pay["secret"] not in text
        assert public["secret"] not in text
        assert store["accounts"][-1]["wallets"]["pay"] == pay["address"]
        assert store["accounts"][-1]["wallets"]["public"] == public["address"]


def test_creation_requires_a_key_password(tmp_path: Path) -> None:
    app, runtime = _app(tmp_path)
    _allow_surname(runtime)
    identity = generate_wallet()
    pay = generate_wallet()
    public = generate_wallet()
    phrase = "alpha beta gamma delta epsilon zeta eta theta"
    runtime.create_login_wallets.return_value = {
        "canonical_name": "Ada Lovelace",
        "identity": identity,
        "pay": {"address": pay["address"], "secret": pay["secret"]},
        "public": {"address": public["address"], "secret": public["secret"]},
    }
    runtime.protect_stored_wallets.return_value = {
        "canonical_name": "Ada Lovelace",
        "identity": {**identity, "recovery_phrase": phrase},
        "pay": {"address": pay["address"], "secret": pay["secret"]},
        "public": {"address": public["address"], "secret": public["secret"]},
    }
    runtime.adopt_solana_login_key.return_value = {
        "canonical_name": "Ada Lovelace",
        "address": identity["address"],
        "public_key": identity["public_key"],
    }
    with client_at(app) as client:
        blank = client.post(
            "/account/wallet/create",
            json={"first_name": "Ada", "surname": "Lovelace", "key_password": "   "},
        )
        assert blank.status_code == 401
        runtime.create_login_wallets.assert_not_called()
        runtime.create_login_wallets.reset_mock()
        created = client.post(
            "/account/wallet/create",
            json={"first_name": "Ada", "surname": "Lovelace", "key_password": "correct horse"},
        )
        assert created.status_code == 200
        runtime.create_login_wallets.assert_called_once_with("Ada Lovelace", password="correct horse")
        protected = client.post("/account/wallet/protect", json={"password": "correct horse"})
        assert protected.status_code == 200
        assert protected.json()["identity"]["recovery_phrase"] == phrase
        runtime.protect_stored_wallets.assert_called_once_with("Ada Lovelace", "correct horse")
        store = json.loads((tmp_path / "human_accounts.json").read_text(encoding="utf-8"))
        text = json.dumps(store)
        assert phrase not in text
        assert identity["secret"] not in text
        assert pay["secret"] not in text
        logged = client.post(
            "/account/wallet/login",
            json={
                "first_name": "Ada",
                "surname": "Lovelace",
                "secret": identity["secret"],
                "key_password": "correct horse",
            },
        )
        assert logged.status_code == 200
        runtime.adopt_solana_login_key.assert_called_once_with(
            "Ada Lovelace",
            identity["secret"],
            password="correct horse",
        )


def _missing_name(_name: str) -> dict[str, str]:
    raise RuntimeError("identity_not_found")


def _registry_for(public_key: str):
    def lookup(_name: str) -> dict[str, object]:
        return {
            "identity_id": "ada",
            "current_key_id": "key",
            "current_key": {"public_key": public_key},
        }

    return lookup


def _pem_headers(runtime: SprawlLightClientRuntime) -> list[bytes]:
    return [path.read_bytes().splitlines()[0] for path in sorted(runtime.paths.keys_dir.glob("*.pem"))]


def test_a_password_encrypts_the_three_keys_and_the_phrase_derives_them(tmp_path: Path) -> None:
    runtime = SprawlLightClientRuntime.from_config(_client_home(tmp_path / "one"))
    runtime.lookup_registry_identity_by_name = _missing_name  # type: ignore[method-assign]
    registered: list[dict[str, object]] = []
    runtime.register_identity_with_registry = lambda **kwargs: registered.append(kwargs) or {"identity_id": "ada"}  # type: ignore[method-assign]
    try:
        runtime.create_login_wallets("Ada Lovelace", password="short")
    except RuntimeError as exc:
        assert str(exc) == "wallet_export_password_invalid"
    else:
        raise AssertionError("expected wallet_export_password_invalid")
    assert registered == []
    created = runtime.create_login_wallets("Ada Lovelace", password="  correct horse  ")
    phrase = created["identity"]["recovery_phrase"]
    assert isinstance(phrase, str) and " " in phrase
    assert created["identity"]["address"] == wallet_from_private_key(derive_wallet_private_key_v1(phrase, "identity"))["address"]
    assert created["pay"]["address"] == wallet_from_private_key(derive_wallet_private_key_v1(phrase, "pay"))["address"]
    assert created["public"]["address"] == wallet_from_private_key(derive_wallet_private_key_v1(phrase, "public"))["address"]
    headers = _pem_headers(runtime)
    assert len(headers) == 4
    assert headers == [b"-----BEGIN ENCRYPTED PRIVATE KEY-----"] * 4
    state = (tmp_path / "one" / "state" / "client.sqlite").read_bytes()
    assert phrase.encode() not in state
    assert created["identity"]["secret"].encode() not in state
    assert created["pay"]["secret"].encode() not in state
    assert created["public"]["secret"].encode() not in state
    document = runtime.export_wallets("Ada Lovelace", "correct horse")
    assert phrase not in document
    assert created["pay"]["secret"] not in document
    try:
        runtime.export_wallets("Ada Lovelace", "another horse")
    except RuntimeError as exc:
        assert str(exc) == "key_password_invalid"
    else:
        raise AssertionError("expected key_password_invalid")

    other = SprawlLightClientRuntime.from_config(_client_home(tmp_path / "two"))
    other.lookup_registry_identity_by_name = _registry_for(created["identity"]["public_key"])  # type: ignore[method-assign]
    other.register_identity_with_registry = lambda **_kwargs: (_ for _ in ()).throw(AssertionError("register"))  # type: ignore[method-assign]
    other.claim_registry_identity_key = lambda **_kwargs: (_ for _ in ()).throw(AssertionError("claim"))  # type: ignore[method-assign]
    imported = other.import_wallets(document, "correct horse")
    assert imported["pay"] == created["pay"]["address"]
    assert _pem_headers(other) == [b"-----BEGIN ENCRYPTED PRIVATE KEY-----"] * 3
    roles = other.ensure_role_wallets("Ada Lovelace", password="correct horse")
    assert roles["pay"] == created["pay"]["address"]
    assert roles["created"] == []

    fresh = SprawlLightClientRuntime.from_config(_client_home(tmp_path / "three"))
    lookup = _registry_for(created["identity"]["public_key"])
    fresh.lookup_registry_identity_by_name = lookup  # type: ignore[method-assign]
    fresh.lookup_registry_identity = lambda _identity_id: lookup("")  # type: ignore[method-assign]
    restored = fresh.adopt_solana_login_key("Ada Lovelace", phrase, password="correct horse")
    assert restored["address"] == created["identity"]["address"]
    again = fresh.ensure_role_wallets("Ada Lovelace", password="correct horse")
    assert again["pay"] == created["pay"]["address"]
    assert again["public"] == created["public"]["address"]
    assert _pem_headers(fresh) == [b"-----BEGIN ENCRYPTED PRIVATE KEY-----"] * 4


def test_protect_wraps_existing_keys_without_minting_a_new_identity(tmp_path: Path) -> None:
    runtime = SprawlLightClientRuntime.from_config(_client_home(tmp_path / "one"))
    runtime.lookup_registry_identity_by_name = _missing_name  # type: ignore[method-assign]
    runtime.register_identity_with_registry = lambda **_kwargs: {"identity_id": "ada"}  # type: ignore[method-assign]
    created = runtime.create_login_wallets("Ada Lovelace")
    assert _pem_headers(runtime) == [b"-----BEGIN PRIVATE KEY-----"] * 4
    protected = runtime.protect_stored_wallets("Ada Lovelace", "correct horse")
    assert protected["identity"]["address"] == created["identity"]["address"]
    assert protected["identity"]["secret"] == created["identity"]["secret"]
    assert protected["pay"]["secret"] == created["pay"]["secret"]
    assert protected["public"]["address"] == created["public"]["address"]
    phrase = protected["identity"]["recovery_phrase"]
    assert isinstance(phrase, str) and phrase != created["identity"].get("recovery_phrase")
    assert _pem_headers(runtime) == [b"-----BEGIN ENCRYPTED PRIVATE KEY-----"] * 4
    state = (tmp_path / "one" / "state" / "client.sqlite").read_bytes()
    assert phrase.encode() not in state
    assert created["pay"]["secret"].encode() not in state
    document = runtime.export_wallets("Ada Lovelace", "correct horse")
    assert phrase not in document
    assert created["identity"]["secret"] not in document
    opened = open_wallet_document(document, "correct horse")
    unwrapped = unwrap_wallet_secrets(phrase, opened["recovery_wrap"])
    assert unwrapped["identity"]["secret"] == created["identity"]["secret"]
    assert unwrapped["pay"]["secret"] == created["pay"]["secret"]
    lookup = _registry_for(created["identity"]["public_key"])
    runtime.lookup_registry_identity_by_name = lookup  # type: ignore[method-assign]
    runtime.lookup_registry_identity = lambda _identity_id: lookup("")  # type: ignore[method-assign]
    try:
        runtime.adopt_solana_login_key("Ada Lovelace", "not the recovery phrase at all")
    except RuntimeError as exc:
        assert str(exc) == "recovery_phrase_invalid"
    else:
        raise AssertionError("expected recovery_phrase_invalid")
