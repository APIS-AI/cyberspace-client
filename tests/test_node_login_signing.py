import base64
from unittest.mock import Mock

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from sprawl_light_client_runtime import NodeTrustError
from test_sprawl_disconnect_intent import _runtime, _stub_login

NONCE = "A0_-" * 8


@pytest.mark.parametrize("value", [None, 123, "", "a"*31, "a"*33, NONCE+"\n",
                                   "a"*31+"é", "a"*31+"+", '{"action":"test","claims":{}}'])
def test_bad_challenge_rejected_before_key_access(tmp_path, value):
    runtime = _runtime(tmp_path)
    runtime._local_key_record = Mock(side_effect=AssertionError("key access"))
    with pytest.raises(RuntimeError, match="invalid_node_challenge"):
        runtime.sign_node_challenge("Alice Mercer", challenge=value)


@pytest.mark.parametrize("flow", ["connect", "wallet", "renew", "direct"])
def test_trust_before_challenge(tmp_path, flow):
    runtime = _runtime(tmp_path)
    signer = runtime.sign_node_challenge
    _stub_login(runtime)
    if flow == "renew":
        runtime.connect()
    runtime._request = Mock(wraps=runtime._request)
    runtime._ensure_node_allowed = Mock(side_effect=NodeTrustError("denied"))
    runtime._local_key_record = Mock(side_effect=AssertionError("key access"))
    with pytest.raises(NodeTrustError):
        if flow == "wallet":
            runtime._issue_wallet_node_challenge("Alice Mercer", "public", "address")
        elif flow == "renew":
            runtime.renew_session()
        elif flow == "direct":
            signer("Alice Mercer", challenge=NONCE)
        else:
            runtime.connect()
    assert [c.args[1] for c in runtime._request.call_args_list] == ["/manifest"]


def test_wallet_rejects_invalid_before_exposing_message(tmp_path):
    runtime = _runtime(tmp_path)
    _stub_login(runtime)
    runtime._remember_wallet_login = Mock(side_effect=AssertionError("stored invalid challenge"))
    with pytest.raises(RuntimeError, match="invalid_node_challenge"):
        runtime._issue_wallet_node_challenge("Alice Mercer", "public", "address")


def test_login_signature_matches_node(tmp_path):
    runtime = _runtime(tmp_path)
    key = Ed25519PrivateKey.generate()
    runtime._request = Mock(return_value={})
    runtime._ensure_node_allowed = Mock()
    runtime._local_key_record = Mock(return_value={})
    runtime._load_private_key = Mock(return_value=key)
    signature = runtime.sign_node_challenge("Alice Mercer", challenge=NONCE)
    key.public_key().verify(base64.b64decode(signature), NONCE.encode("ascii"))
