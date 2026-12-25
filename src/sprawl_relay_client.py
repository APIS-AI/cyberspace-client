"""Private relay credential and authenticated packet handling."""
import base64
import json
import os
import re
import stat
import tempfile
from datetime import UTC, datetime
from urllib.request import HTTPRedirectHandler

from cryptography.exceptions import InvalidSignature, InvalidTag
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PrivateKey, X25519PublicKey
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def save_caller(directory, local_id, endpoint, session_id, token):
    if not isinstance(token, str) or not re.fullmatch(r"[A-Za-z0-9_-]{43}", token):
        raise RuntimeError("relay_caller_required")
    if not isinstance(session_id, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,128}", session_id):
        raise RuntimeError("relay_session_invalid")
    with tempfile.NamedTemporaryFile(mode="w", dir=directory, delete=False) as stream:
        try:
            json.dump([local_id, endpoint.rstrip("/"), session_id, token], stream)
            stream.close()
            os.replace(stream.name, directory / "relay-caller.json")
        finally:
            if os.path.exists(stream.name):
                os.unlink(stream.name)


def caller(directory, session, endpoint, session_id):
    if not session or session["relay_url"].rstrip("/") != endpoint or session["relay_session_id"] != session_id:
        raise RuntimeError("relay_session_mismatch")
    try:
        fd = os.open(directory / "relay-caller.json", os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        with os.fdopen(fd) as stream:
            info = os.fstat(fd)
            if stat.S_ISREG(info.st_mode) and info.st_uid == os.getuid() and not info.st_mode & 0o077:
                record = json.load(stream)
                if (isinstance(record, list) and len(record) == 4
                        and record[:3] == [session["local_relay_session_id"], endpoint, session_id]
                        and isinstance(record[3], str) and re.fullmatch(r"[A-Za-z0-9_-]{43}", record[3])):
                    return record[3]
    except (OSError, ValueError):
        pass
    raise RuntimeError("relay_caller_required")


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()


def verify(key, action, claims, signature):
    public = Ed25519PublicKey.from_public_bytes(base64.b64decode(key, validate=True))
    public.verify(base64.b64decode(signature, validate=True), canonical({"action": action, "claims": claims}))


def prepare(directory, session, packet, payload, check_pin):
    # Only independently provisioned signing keys may authorize this route.
    try:
        probe = session["destination_probe"]
        trust = json.loads((directory / "relay-trust.json").read_text())
        node = session["destination_node_url"]
        relay = session["relay_url"].rstrip("/")
        node_key = trust["nodes"][node]
        relay_key = trust["relays"][relay]
        if probe["status"] not in ("verified", "cached") or probe["relay_transport_key_type"] != "x25519_aesgcm_v2":
            raise ValueError
        claims = {k: probe[k] for k in ("relay_public_key", "relay_transport_key_type", "valid_until")}
        claims.update(destination_node_url=node, destination_node_id=session["destination_node_id"])
        if not session["destination_node_id"] or datetime.fromisoformat(claims["valid_until"]) <= datetime.now(UTC):
            raise ValueError
        verify(node_key, "node.relay_key.v2", claims, probe["signature"])
        peer = X25519PublicKey.from_public_bytes(base64.b64decode(claims["relay_public_key"], validate=True))
        private = X25519PrivateKey.generate()
        shared = private.exchange(peer)
    except (KeyError, OSError, ValueError, TypeError, OverflowError, InvalidSignature):
        raise RuntimeError("relay_authentication_required") from None
    check_pin(node, {"node": {"signing_key_type": "ed25519", "signing_public_key": node_key}})
    binding = {k: session[k] for k in ("relay_id", "relay_session_id", "destination_node_id", "client_mode")}
    binding.update({k: packet[k] for k in ("packet_id", "receipt_nonce", "expires_at")})
    aad = canonical(binding)
    keys = HKDF(algorithm=hashes.SHA256(), length=64, salt=None, info=b"sprawl_relay_transport_v2").derive(shared)
    nonce = os.urandom(12)
    public = private.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)
    envelope = dict(alg="x25519_aesgcm_v2", ephemeral_public_key=base64.b64encode(public).decode(),
                    nonce=base64.b64encode(nonce).decode(),
                    ciphertext=base64.b64encode(AESGCM(keys[:32]).encrypt(nonce, canonical(payload), aad)).decode())
    packet["envelope_ciphertext"] = base64.b64encode(canonical(envelope)).decode()
    size = len(packet["envelope_ciphertext"])

    def unpack(result):
        try:
            if not isinstance(result, dict) or any(result[k] != binding[k] for k in (
                    "relay_session_id", "packet_id", "receipt_nonce")):
                raise ValueError
            for field, kind, key, domain in (
                ("forwarding_receipt", "forwarded", relay_key, "relay.receipt.v1"),
                ("node_receipt", "accepted", node_key, "node.relay_receipt.v2"),
            ):
                receipt = dict(result[field])
                signature = receipt.pop("signature")
                verify(key, domain, receipt, signature)
                issued = datetime.fromisoformat(receipt["issued_at"])
                if (issued.tzinfo is None or issued > datetime.fromisoformat(binding["expires_at"])
                        or type(receipt["byte_count"]) is not int or type(receipt["packet_count"]) is not int
                        or receipt["receipt_kind"] != kind or receipt["byte_count"] != size
                        or receipt["packet_count"] != 1 or not receipt["receipt_id"]
                        or receipt["metadata"]["packet_id"] != binding["packet_id"]
                        or any(receipt[k] != binding[k] for k in (
                            "relay_id", "relay_session_id", "destination_node_id", "receipt_nonce", "expires_at"))):
                    raise ValueError
            reply = result["response"]
            if reply["alg"] != envelope["alg"] or datetime.fromisoformat(binding["expires_at"]) <= datetime.now(UTC):
                raise ValueError
            clear = AESGCM(keys[32:]).decrypt(base64.b64decode(reply["nonce"], validate=True),
                                              base64.b64decode(reply["ciphertext"], validate=True), aad)
            value = json.loads(clear)
            if not isinstance(value, dict):
                raise ValueError
            return value
        except (KeyError, TypeError, ValueError, InvalidSignature, InvalidTag):
            raise RuntimeError("relay_response_invalid") from None

    return unpack
