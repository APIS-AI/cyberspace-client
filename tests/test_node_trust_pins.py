import base64
from dataclasses import replace
from unittest.mock import Mock

import pytest

from sprawl_light_client_runtime import NodeTrustError
from test_sprawl_disconnect_intent import _runtime, _stub_login

REMOTE = "https://node.invalid"


def manifest(value):
    return {"node": {"node_id": "one", "signing_key_type": "ed25519",
                     "signing_public_key": base64.b64encode(value * 32).decode()}}


@pytest.mark.parametrize("claim", [{"relay_mode": "enabled"}, {"public_access_mode": "relay"}])
def test_direct_permission_is_local(tmp_path, claim):
    rt = _runtime(tmp_path)
    rt.config = replace(rt.config, node_endpoint=REMOTE)
    assert not rt._node_trust_allows_connection({"node": claim})


def test_denied_before_manifest(tmp_path):
    rt = _runtime(tmp_path)
    rt._request = Mock(side_effect=AssertionError("unexpected network"))
    with pytest.raises(NodeTrustError):
        rt.connect(node_endpoint=REMOTE)
    rt._request.assert_not_called()


def test_loopback_revocation(tmp_path):
    rt = _runtime(tmp_path)
    rt.untrust_node()
    with pytest.raises(NodeTrustError):
        rt._ensure_node_allowed(manifest(b"a"))


@pytest.mark.parametrize("changed", [manifest(b"b"), {}, {"node": {"signing_public_key": "bad"}}])
def test_pin_survives_cache_refresh_and_restart(tmp_path, changed):
    rt = _runtime(tmp_path)
    rt._ensure_node_allowed(manifest(b"a"))
    rt._save_manifest(changed)
    rt.close()
    rt = _runtime(tmp_path)
    with pytest.raises(NodeTrustError):
        rt._ensure_node_allowed(changed)
    rt._ensure_node_allowed(manifest(b"a"))


def test_remote_key_required_and_pins_are_per_endpoint(tmp_path):
    rt = _runtime(tmp_path)
    rt._ensure_node_allowed(manifest(b"a"))
    rt.config = replace(rt.config, node_endpoint=REMOTE)
    rt.trust_node(trusted=True)
    for invalid in ({}, {"node": {"signing_key_type": "ed25519", "signing_public_key": "bad"}}):
        with pytest.raises(NodeTrustError):
            rt._ensure_node_allowed(invalid)
    rt._ensure_node_allowed(manifest(b"b"))


def test_relay_still_checks_continuity(tmp_path):
    rt = _runtime(tmp_path)
    rt.config = replace(rt.config, node_endpoint=REMOTE, relay_endpoint="https://relay.invalid", relay_mode="relay")
    rt._ensure_node_allowed(manifest(b"a"))
    with pytest.raises(NodeTrustError):
        rt._ensure_node_allowed(manifest(b"b"))


@pytest.mark.parametrize("flow", ["connect", "wallet", "renew"])
def test_changed_key_stops_login(tmp_path, flow):
    rt = _runtime(tmp_path)
    check = rt._ensure_node_allowed
    _stub_login(rt)
    if flow == "renew":
        rt.connect()
    rt._ensure_node_allowed = check
    check(manifest(b"a"))
    rt._request = Mock(return_value=manifest(b"b"))
    with pytest.raises(NodeTrustError):
        if flow == "wallet":
            rt._issue_wallet_node_challenge("Ada Tester", "key", "address")
        elif flow == "renew":
            rt.renew_session()
        else:
            rt.connect()
    assert [call.args[1] for call in rt._request.call_args_list] == ["/manifest"]


def test_existing_session_seeds_pin(tmp_path):
    rt = _runtime(tmp_path)
    check = rt._ensure_node_allowed
    _stub_login(rt)
    rt.connect()
    with rt._connect(rt.paths.state_db) as conn:
        conn.execute("UPDATE client_sessions SET seen_signing_public_key = ?",
                     (manifest(b"a")["node"]["signing_public_key"],))
    with pytest.raises(NodeTrustError, match="node_signing_key_mismatch"):
        check(manifest(b"b"))
    check(manifest(b"a"))


@pytest.mark.parametrize("switch", [True, False])
def test_wallet_rechecks_before_sending_signature(tmp_path, switch):
    rt = _runtime(tmp_path)
    wallet = Mock()
    wallet.normalize_public_key.return_value = ("key", "address")
    rt._solana = lambda: wallet
    rt._request = Mock(side_effect=[manifest(b"a"), {"identity_id": "id"},
                                    {"login_id": "login", "challenge": "a" * 32}])
    rt._issue_wallet_node_challenge("Ada Tester", "key", "address")
    if switch:
        rt.config = replace(rt.config, node_endpoint="http://localhost:10")
    rt._request = Mock(return_value=manifest(b"b"))
    with pytest.raises(NodeTrustError, match="wallet_destination_mismatch" if switch else "node_signing_key_mismatch"):
        rt.complete_wallet_login("Ada Tester", "key", "signature", login_id="login")
    assert [call.args[1] for call in rt._request.call_args_list] == ([] if switch else ["/manifest"])
