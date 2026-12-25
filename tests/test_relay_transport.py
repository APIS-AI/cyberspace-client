import base64
import io
import json
from dataclasses import replace
from unittest.mock import Mock

import pytest

from test_sprawl_disconnect_intent import _runtime

TOKEN = "T" * 43
URL = "https://relay.invalid"


@pytest.fixture
def client(tmp_path):
    rt = _runtime(tmp_path)
    rt.config = replace(rt.config, relay_endpoint=URL, relay_mode="relay")
    yield rt
    rt.close()


def issued(rt):
    return dict(relay_session_id="sid", relay_id="relay", caller_token=TOKEN,
                destination_node_url=rt.config.node_endpoint, destination_node_id="node",
                client_mode=rt.config.relay_client_mode, status="active",
                lease_started_at="2026-01-01T00:00:00+00:00",
                lease_expires_at="2099-01-01T00:00:00+00:00",
                destination_probe=dict(status="verified", relay_transport_key_type="x25519_aesgcm_v1",
                                       relay_public_key=base64.b64encode(b"x"*32).decode()))


def test_private_caller_survives_restart(client, tmp_path, monkeypatch):
    row = client._store_local_relay_session(issued(client))
    assert TOKEN not in json.dumps(row)
    assert row["destination_probe"] == issued(client)["destination_probe"]
    rt = _runtime(tmp_path)
    rt.config = client.config
    opener = Mock()
    monkeypatch.setattr("urllib.request.build_opener", lambda *a: opener)
    for suffix in ("", "/forward", "/receipts", "/close"):
        opener.open.return_value = io.BytesIO(b'{"session":{"status":"closed"}}')
        if suffix == "/close":
            rt.close_relay_session()
        else:
            rt._relay_request("GET" if not suffix else "POST", "/sessions/sid"+suffix)
        assert opener.open.call_args.args[0].get_header("X-sprawl-caller-token") == TOKEN
    assert not rt._active_relay_session()
    rt.close()


def test_unattested_probe_never_forwards(client):
    client._store_local_relay_session(issued(client))
    client._relay_request = Mock(side_effect=AssertionError("forwarded"))
    with pytest.raises(RuntimeError, match="relay_authentication_required"):
        client._relay_transport_request("GET", "/manifest")
    client._relay_request.assert_not_called()


def test_relay_switch_blocks_token(client):
    client._store_local_relay_session(issued(client))
    client.config = replace(client.config, relay_endpoint="https://other.invalid")
    assert not client._relay_session_usable(client._active_relay_session())


@pytest.mark.parametrize("fault", ["none", "key", "pin", "aad", "plaintext", "node", "relay", "packet", "ciphertext"])
def test_authenticated_exchange(client, fault):
    from datetime import UTC, datetime
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
    from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PrivateKey, X25519PublicKey
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    from cryptography.hazmat.primitives.kdf.hkdf import HKDF
    from cryptography.exceptions import InvalidTag

    def enc(raw):
        return base64.b64encode(raw).decode()

    def wire(obj):
        return json.dumps(obj, sort_keys=True, separators=(",", ":")).encode()

    def sign(key, action, claims):
        return enc(key.sign(wire(dict(action=action, claims=claims))))

    node, relay = Ed25519PrivateKey.generate(), Ed25519PrivateKey.generate()
    peer = X25519PrivateKey.generate()
    row = issued(client)
    target = row["destination_node_url"]
    trust = dict(nodes={target: enc(node.public_key().public_bytes_raw())},
                 relays={URL: enc(relay.public_key().public_bytes_raw())})
    (client.paths.keys_dir / "relay-trust.json").write_bytes(wire(trust))
    alg = "x25519_aesgcm_v2"
    probe = dict(relay_public_key=enc(peer.public_key().public_bytes_raw()),
                 relay_transport_key_type=alg, valid_until=row["lease_expires_at"])
    claims = dict(probe, destination_node_url=target, destination_node_id="node")
    probe.update(status="cached", signature=sign(node, "node.relay_key.v2", claims))
    if fault == "key":
        probe["relay_public_key"] = enc(b"a"*32)
    row["destination_probe"] = probe
    client._store_local_relay_session(row)

    def forward(method, path, packet):
        assert path == "/sessions/sid/forward" and method == "POST"
        envelope = json.loads(base64.b64decode(packet["envelope_ciphertext"]))
        ephemeral = X25519PublicKey.from_public_bytes(base64.b64decode(envelope["ephemeral_public_key"]))
        material = HKDF(algorithm=hashes.SHA256(), length=64, salt=None,
                        info=b"sprawl_relay_transport_v2").derive(peer.exchange(ephemeral))
        binding = dict(relay_id="relay", relay_session_id="sid", destination_node_id="node",
                       client_mode=row["client_mode"], packet_id=packet["packet_id"],
                       receipt_nonce=packet["receipt_nonce"], expires_at=packet["expires_at"])
        aad = wire(binding)
        nonce, cipher = (base64.b64decode(envelope[k]) for k in ("nonce", "ciphertext"))
        with pytest.raises(InvalidTag):
            AESGCM(material[:32]).decrypt(nonce, cipher, wire(dict(binding, packet_id="other")))
        inner = json.loads(AESGCM(material[:32]).decrypt(nonce, cipher, aad))
        assert inner["headers"] == {"X-Sprawl-Session-Token": "test-only"}
        result = dict(relay_session_id="sid", packet_id=packet["packet_id"], receipt_nonce=packet["receipt_nonce"])
        for field, kind, key, domain in (
            ("forwarding_receipt", "forwarded", relay, "relay.receipt.v1"),
            ("node_receipt", "accepted", node, "node.relay_receipt.v2"),
        ):
            receipt = dict(relay_id="relay", relay_session_id="sid", receipt_nonce=packet["receipt_nonce"],
                           destination_node_id="node", receipt_kind=kind, packet_count=1, receipt_id=kind,
                           issued_at=datetime.now(UTC).isoformat(), expires_at=packet["expires_at"],
                           byte_count=len(packet["envelope_ciphertext"]), metadata={"packet_id": packet["packet_id"]})
            if fault == "packet":
                receipt["metadata"]["packet_id"] = "wrong"
            receipt["signature"] = sign(key, domain, receipt)
            if fault == ("node" if kind == "accepted" else "relay"):
                receipt["signature"] = ""
            result[field] = receipt
        reply = AESGCM(material[32:]).encrypt(nonce, b'{"ok":true}', b"" if fault == "aad" else aad)
        result["response"] = ({"ok": True} if fault == "plaintext" else
                              dict(alg=alg, nonce=enc(nonce), ciphertext=enc(reply if fault != "ciphertext" else reply[:-1])))
        return {"result": result}

    client._relay_request = Mock(side_effect=forward)
    def send():
        return client._relay_transport_request("GET", "/manifest", headers={"X-Sprawl-Session-Token": "test-only"})

    if fault == "pin":
        client._check_node_pin(target, {"node": {"signing_key_type": "ed25519",
                                                 "signing_public_key": enc(b"b"*32)}})
        with pytest.raises(RuntimeError, match="node_signing_key_mismatch"):
            send()
        client._relay_request.assert_not_called()
    elif fault == "none":
        assert send() == {"ok": True}
    elif fault == "key":
        with pytest.raises(RuntimeError, match="relay_authentication_required"):
            send()
        client._relay_request.assert_not_called()
    else:
        with pytest.raises(RuntimeError, match="relay_response_invalid"):
            send()
