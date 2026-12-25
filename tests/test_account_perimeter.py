import pytest

from client_test_support import client_at
from sprawl_local_auth import HUMAN_COOKIE
from test_sprawl_wallet_login import _app, _allow_surname
from test_sprawl_disconnect_intent import _runtime

NAME = {"first_name": "Ada", "surname": "Lovelace"}
PASSWORD = "example-only"


@pytest.mark.parametrize("host", ["other.invalid:9011", "localhost:9012", "localhost"])
def test_bound_authority(tmp_path, host):
    app, runtime = _app(tmp_path)
    with client_at(app, base_url="http://localhost:9011") as client:
        response = client.post("/account/logout", headers={"Host": host, "Origin": "http://" + host})
        assert response.status_code == 403


@pytest.mark.parametrize("path", ["register", "wallet/create", "session", "wallet/saved/login"])
def test_local_account_only(tmp_path, path):
    app, _ = _app(tmp_path)
    with client_at(app, host="192.0.2.10") as client:
        assert client.post("/account/" + path, json={}).status_code == 403


def test_password_account(tmp_path):
    app, runtime = _app(tmp_path)
    _allow_surname(runtime)
    with client_at(app) as client:
        assert client.post("/account/register", json=dict(NAME, password=PASSWORD)).status_code == 200
        runtime.ensure_local_identity_key.assert_called_once_with("Ada Lovelace", key_type="ed25519", passphrase=PASSWORD)
        assert client.post("/account/wallet/export", json={"password": "different"}).status_code == 401
        runtime.export_wallets.assert_not_called()
        client.cookies.clear()
        runtime.open_saved_login_wallet.return_value = {"canonical_name": "Ada Lovelace", "address": "test"}
        for password in ("", "different", PASSWORD):
            response = client.post("/account/wallet/saved/login", json=dict(NAME, key_password=password))
            assert response.status_code == 401
            assert HUMAN_COOKIE not in response.cookies


def test_plaintext_is_not_password_proof(tmp_path):
    runtime = _runtime(tmp_path)
    try:
        runtime.ensure_local_identity_key("Ada Lovelace", key_type="ed25519")
        with pytest.raises(RuntimeError, match="key_password_required"):
            runtime.verify_wallet_password("Ada Lovelace", "different")
    finally:
        runtime.close()


def test_encrypted_key_requires_original_password(tmp_path):
    runtime = _runtime(tmp_path)
    try:
        runtime.ensure_local_identity_key("Ada Lovelace", key_type="ed25519", passphrase=PASSWORD)
        with pytest.raises(RuntimeError, match="key_password_invalid"):
            runtime.verify_wallet_password("Ada Lovelace", "different")
        runtime.verify_wallet_password("Ada Lovelace", PASSWORD)
    finally:
        runtime.close()


def test_wallet_export_requires_key_unlock(tmp_path):
    app, runtime = _app(tmp_path)
    _allow_surname(runtime)
    runtime.create_login_wallets.return_value = {
        "canonical_name": "Ada Lovelace",
        **{role: {"address": role} for role in ("identity", "pay", "public")},
    }
    with client_at(app) as client:
        assert client.post("/account/wallet/create", json=NAME).status_code == 401
        runtime.create_login_wallets.assert_not_called()
        assert client.post("/account/wallet/create", json=dict(NAME, key_password=PASSWORD)).status_code == 200
        runtime.verify_wallet_password.side_effect = RuntimeError("key_password_invalid")
        for action in ("export", "protect"):
            response = client.post("/account/wallet/" + action, json={"password": "different"})
            assert response.status_code == 401
        runtime.export_wallets.assert_not_called()
        runtime.protect_stored_wallets.assert_not_called()


def test_registration_encrypts_new_identity(tmp_path):
    from sprawl_light_client_api import create_app

    runtime = _runtime(tmp_path)
    try:
        app = create_app(tmp_path / "config.toml", runtime=runtime)
        client = client_at(app)
        assert client.post("/account/register", json=dict(NAME, password=PASSWORD)).status_code == 200
        runtime.verify_wallet_password("Ada Lovelace", PASSWORD)
    finally:
        runtime.close()
