from __future__ import annotations

import json
import stat

import pytest

from sprawl_plugin_credentials import PluginCredentialDenied, PluginCredentialStore
from sprawl_plugin_network import PluginHostCredential, PluginHttpResult


SECRET = "s3cret-token-value"
ROTATED = "rotated-token-value"
GRANT = {"external_hosts": ["api.example.com"], "internal_targets": []}
BOTH = {"external_hosts": ["api.example.com", "cdn.example.com"], "internal_targets": []}
PEM = """-----BEGIN PRIVATE KEY-----
b3Blbi1zZXNhbWU=
-----END PRIVATE KEY-----
"""


def _store(tmp_path):
    return PluginCredentialStore(tmp_path / "credentials.db")


def _calls(store, credential_id, url, responses, grant=GRANT, headers=None):
    calls = []

    def resolve(host, port):
        return ["1.2.3.4"] if host == "api.example.com" else ["8.8.8.8"]

    def transact(request):
        calls.append(request)
        response = responses[len(calls) - 1]
        if isinstance(response, Exception):
            raise response
        return response

    try:
        result = store.exchange(
            "mail",
            credential_id,
            grant,
            url,
            headers=headers,
            resolve=resolve,
            transact=transact,
        )
    except PluginCredentialDenied:
        return calls, None
    return calls, result


def _bearer(request) -> str:
    for key, value in request.headers:
        if key.casefold() == "authorization":
            return value
    return ""


def test_issue_hides_the_secret_and_keeps_the_file_private(tmp_path) -> None:
    store = _store(tmp_path)
    record = store.issue("mail", "api.example.com", SECRET, label="API")
    rendered = json.dumps({"record": record, "list": store.credentials("mail"), "audit": store.audit_events("mail")})
    assert record["destination"] == "https://api.example.com"
    assert record["state"] == "active"
    assert record["generation"] == 1
    assert "secret" not in record
    assert SECRET not in rendered
    assert "Bearer" not in rendered
    assert SECRET.encode() in store.path.read_bytes()
    assert stat.S_IMODE(store.path.stat().st_mode) == 0o600
    assert store.audit_events("mail")[0]["event_kind"] == "issued"


def test_exchange_sends_the_bearer_only_to_that_host_and_redacts_the_body(tmp_path) -> None:
    store = _store(tmp_path)
    record = store.issue("mail", "API.Example.COM", SECRET)
    calls, result = _calls(
        store,
        record["credential_id"],
        "https://api.example.com/v1",
        [PluginHttpResult(200, body=f"token={SECRET}".encode())],
    )
    assert result is not None
    assert result.body == b"token=[redacted]"
    assert result.hops == 1
    assert calls[0].addresses == ("1.2.3.4",)
    assert _bearer(calls[0]) == f"Bearer {SECRET}"
    assert SECRET not in json.dumps(store.audit_events("mail"))
    rendered = json.dumps(store.credentials("mail"))
    assert SECRET not in rendered


def test_redirect_to_another_host_or_scheme_does_not_send_the_bearer(tmp_path) -> None:
    store = _store(tmp_path)
    record = store.issue("mail", "api.example.com", SECRET)
    calls, result = _calls(
        store,
        record["credential_id"],
        "https://api.example.com/start",
        [
            PluginHttpResult(302, {"Location": "https://cdn.example.com/file"}),
            PluginHttpResult(200, body=b"file"),
        ],
        grant=BOTH,
    )
    assert result is not None and result.body == b"file"
    assert _bearer(calls[0]) == f"Bearer {SECRET}"
    assert _bearer(calls[1]) == ""
    assert SECRET.encode() not in b"".join(value.encode() for _key, value in calls[1].headers)

    same, kept = _calls(
        store,
        record["credential_id"],
        "https://api.example.com/start",
        [
            PluginHttpResult(302, {"Location": "/next"}),
            PluginHttpResult(200, body=b"next"),
        ],
    )
    assert kept is not None and kept.body == b"next"
    assert _bearer(same[0]) == f"Bearer {SECRET}"
    assert _bearer(same[1]) == f"Bearer {SECRET}"

    downgraded, dropped = _calls(
        store,
        record["credential_id"],
        "https://api.example.com/start",
        [
            PluginHttpResult(302, {"Location": "http://api.example.com/plain"}),
            PluginHttpResult(200, body=b"plain"),
        ],
    )
    assert dropped is not None and dropped.body == b"plain"
    assert _bearer(downgraded[0]) == f"Bearer {SECRET}"
    assert _bearer(downgraded[1]) == ""


def test_plugin_supplied_authorization_is_not_forwarded(tmp_path) -> None:
    store = _store(tmp_path)
    record = store.issue("mail", "api.example.com", SECRET)
    calls, result = _calls(
        store,
        record["credential_id"],
        "https://api.example.com/v1",
        [PluginHttpResult(200, body=b"ok")],
        headers={"Authorization": "Bearer plugin-secret", "Accept": "text/plain"},
    )
    assert result is not None
    assert _bearer(calls[0]) == f"Bearer {SECRET}"
    assert "plugin-secret" not in json.dumps(calls[0].headers)
    assert ("Accept", "text/plain") in calls[0].headers


def test_rotation_replaces_the_bearer_and_revocation_does_not_dial(tmp_path) -> None:
    store = _store(tmp_path)
    record = store.issue("mail", "api.example.com", SECRET)
    rotated = store.rotate("mail", record["credential_id"], ROTATED)
    assert rotated["generation"] == 2
    assert SECRET.encode() not in store.path.read_bytes()
    assert ROTATED.encode() in store.path.read_bytes()
    assert ROTATED not in json.dumps(store.audit_events("mail"))
    calls, result = _calls(
        store,
        record["credential_id"],
        "https://api.example.com/v1",
        [PluginHttpResult(200, body=b"ok")],
    )
    assert result is not None
    assert _bearer(calls[0]) == f"Bearer {ROTATED}"
    assert SECRET.encode() not in calls[0].headers[0][1].encode()

    revoked = store.revoke("mail", record["credential_id"])
    assert revoked["state"] == "revoked"
    assert ROTATED.encode() not in store.path.read_bytes()
    assert SECRET not in json.dumps(revoked)
    stopped, denied = _calls(
        store,
        record["credential_id"],
        "https://api.example.com/v1",
        [PluginHttpResult(200, body=b"ok")],
    )
    assert denied is None
    assert stopped == []


def test_a_neighbor_cannot_use_rotate_or_revoke_the_credential(tmp_path) -> None:
    store = _store(tmp_path)
    record = store.issue("mail", "api.example.com", SECRET)
    with pytest.raises(PluginCredentialDenied) as used:
        store.exchange(
            "other",
            record["credential_id"],
            GRANT,
            "https://api.example.com/v1",
            resolve=lambda host, port: ["1.2.3.4"],
            transact=lambda request: PluginHttpResult(200, body=b"no"),
        )
    assert used.value.code == "credential_denied"
    assert SECRET not in str(used.value)
    with pytest.raises(PluginCredentialDenied) as rotated:
        store.rotate("other", record["credential_id"], ROTATED)
    assert rotated.value.code == "credential_denied"
    with pytest.raises(PluginCredentialDenied) as revoked:
        store.revoke("other", record["credential_id"])
    assert revoked.value.code == "credential_denied"
    assert store.credentials("other") == []
    assert store.credentials("mail")[0]["state"] == "active"
    assert store.credentials("mail")[0]["generation"] == 1
    assert SECRET.encode() in store.path.read_bytes()
    rendered = json.dumps(store.audit_events("other"))
    assert SECRET not in rendered


def test_wrong_host_scheme_port_and_grant_do_not_dial(tmp_path) -> None:
    store = _store(tmp_path)
    record = store.issue("mail", "api.example.com:8443", SECRET)
    cases = (
        ("https://cdn.example.com/v1", BOTH, "credential_destination"),
        ("http://api.example.com/v1", GRANT, "credential_destination"),
        ("https://api.example.com/v1", GRANT, "credential_destination"),
        ("https://api.example.com:8443/v1", {"external_hosts": ["other.example"], "internal_targets": []}, "destination_not_granted"),
    )
    for url, grant, code in cases:
        with pytest.raises(PluginCredentialDenied) as caught:
            store.exchange(
                "mail",
                record["credential_id"],
                grant,
                url,
                resolve=lambda host, port: (_ for _ in ()).throw(AssertionError("resolved")),
                transact=lambda request: (_ for _ in ()).throw(AssertionError("dialed")),
            )
        assert caught.value.code == code
        assert SECRET not in str(caught.value)


def test_private_names_platform_keys_and_plugin_paths_are_rejected(tmp_path) -> None:
    store = _store(tmp_path)
    for destination in (
        "127.0.0.1",
        "localhost",
        "metadata.google.internal",
        "10.1.2.3",
        "*.example.com",
        "user:s3cret@api.example.com",
    ):
        with pytest.raises(PluginCredentialDenied) as caught:
            store.issue("mail", destination, SECRET)
        assert caught.value.code == "credential_rejected"
        assert SECRET not in str(caught.value)
    with pytest.raises(PluginCredentialDenied) as pem:
        store.issue("mail", "api.example.com", PEM)
    assert pem.value.code == "credential_rejected"
    assert "BEGIN PRIVATE KEY" not in str(pem.value)
    assert store.credentials("mail") == []

    link = tmp_path / "linked.db"
    link.symlink_to(tmp_path / "credentials.db")
    with pytest.raises(PluginCredentialDenied) as linked:
        PluginCredentialStore(link)
    assert linked.value.code == "store_path_rejected"
    root = tmp_path / "plugins"
    root.mkdir()
    with pytest.raises(PluginCredentialDenied) as inside:
        PluginCredentialStore(root / "mail" / "credentials.db", plugin_roots=(root,))
    assert inside.value.code == "store_path_rejected"


def test_host_credential_repr_omits_the_secret() -> None:
    credential = PluginHostCredential(
        host="api.example.com",
        port=443,
        scheme="https",
        authorization=f"Bearer {SECRET}",
    )
    assert SECRET not in repr(credential)
    assert SECRET not in str(credential)


def test_active_credentials_stop_at_thirty_two(tmp_path) -> None:
    store = _store(tmp_path)
    for index in range(32):
        store.issue("mail", "api.example.com", f"s3cret-token-val{index:02d}")
    with pytest.raises(PluginCredentialDenied) as caught:
        store.issue("mail", "api.example.com", "s3cret-token-extra")
    assert caught.value.code == "credential_limit"
    assert len(store.credentials("mail")) == 32
