import base64
import json

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

from sprawl_light_client_runtime import SprawlLightClientRuntime


@pytest.fixture
def signing_client():
    runtime = object.__new__(SprawlLightClientRuntime)
    private = Ed25519PrivateKey.generate()
    runtime._require_session = lambda: {"identity_id": "owner"}
    runtime._active_registry_identity_name = lambda: "Alice Mercer"
    runtime._require_canonical_identity_name = lambda name: name
    runtime._local_key_record = lambda name, key_type: {"public_key": "test"}
    runtime._load_private_key = lambda record, passphrase: private
    runtime._registry_request = lambda method, path, body: {"path": path, "body": body}
    return runtime, private


def check(key, action, body, **bound):
    claims = dict(body, **bound)
    signature = base64.b64decode(claims.pop("auth_signature"))
    claims.pop("claim_token", None)
    message = json.dumps({"action": action, "claims": claims}, sort_keys=True, separators=(",", ":"))
    key.public_key().verify(signature, message.encode())


def test_owner_service_calls(signing_client):
    runtime, key = signing_client
    relay = runtime.register_relay_with_registry(relay_id="relay", display_name="Relay", endpoint="https://example.org")
    assert relay["path"] == "/relays/register"
    check(key, "relay.register", relay["body"], identity_id="owner")
    for kind in ("node", "relay"):
        result = runtime.change_registry_service_key(kind, "id", public_key="example")
        assert result["path"] == f"/{kind}s/id/signing_key"
        check(key, kind + ".publish_signing_key", result["body"], identity_id="owner")
        result = runtime.change_registry_service_key(kind, "id", revoke=True)
        check(key, kind + ".revoke_signing_key", result["body"], identity_id="owner")


@pytest.mark.parametrize("reserved", [False, True])
def test_wallet_proof(signing_client, reserved):
    runtime, key = signing_client
    public = base64.b64encode(key.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw)).decode()
    name = "Alice Mercer"
    if reserved:
        result = runtime.claim_registry_identity_key(canonical_name_display=name, public_key=public,
                                                     identity_id="reserved", claim_token="test-only")
        check(key, "identity.claim_key", result["body"], identity_id="reserved")
    else:
        result = runtime.register_identity_with_registry(canonical_name_display=name, public_key=public,
                                                         identity_kind="human", key_type="ed25519")
        check(key, "identity.register", result["body"])

    def lookup(_):
        if reserved:
            return {"identity_id": "reserved"}
        raise RuntimeError("identity_not_found")

    runtime.lookup_registry_identity_by_name = lookup
    runtime._issue_wallet_node_challenge = lambda *args: {"phase": "login"}
    requests = []
    runtime._registry_request = lambda method, path, body: requests.append((path, body))
    start = runtime.begin_wallet_login(name, public)
    signature = base64.b64encode(key.sign(start["message"].encode())).decode()
    runtime.complete_wallet_login(name, public, signature, bind_id=start["bind_id"], claim_token="test-only")
    path, body = requests.pop()
    assert path == result["path"]
    if reserved:
        assert body["claim_token"] == "test-only"
        check(key, "identity.claim_key", body, identity_id="reserved")
    else:
        assert "claim_token" not in body
        check(key, "identity.register", body)


@pytest.mark.parametrize("action", ["create", "update"])
def test_role_permissions_signed_once_in_order(signing_client, action):
    runtime, key = signing_client
    args = dict(group_id="group", display_name="Manager",
                permissions=["group.role.assign", "", " group.role.assign ", "group.member.add"])
    if action == "create":
        result = runtime.create_registry_network_group_role(**args)
    else:
        result = runtime.update_registry_network_group_role(role_id="role", **args)
    assert result["body"]["permissions"] == ["group.role.assign", "group.member.add"]
    check(key, f"network_group.role.{action}", result["body"], identity_id="owner")


def test_network_group_read_proofs(signing_client):
    runtime, key = signing_client
    runtime._local_active_session = runtime._require_session
    for lookup, suffix, action, field in (
        (runtime.lookup_registry_network_group, "a%20b/detail/query", "read", "group_id"),
        (runtime.lookup_registry_network_group_by_key, "lookup/by-key/a%20b", "by_key", "group_key"),
        (runtime.list_registry_network_group_members, "a%20b/members/query", "members", "group_id"),
        (runtime.list_registry_network_group_roles, "a%20b/roles/query", "roles", "group_id"),
    ):
        result = lookup("a b")
        assert result["path"] == "/network-groups/" + suffix
        assert result["body"][field] == "a b"
        assert result["body"]["acting_identity_id"] == "owner"
        check(key, "network_group." + action, result["body"], identity_id="owner")
