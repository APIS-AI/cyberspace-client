from __future__ import annotations

import pytest

from sprawl_plugin_network import (
    PluginHttpResult,
    PluginNetworkDenied,
    connect_pinned,
    load_plugin_network_grant,
    plugin_network_exchange,
)


EXTERNAL = {"external_hosts": ["api.example.com"], "internal_targets": []}


def _exchange(grant, url, resolve, responses, **kwargs):
    calls = []

    def transact(request):
        calls.append(request)
        response = responses[len(calls) - 1]
        if isinstance(response, Exception):
            raise response
        return response

    try:
        result = plugin_network_exchange(
            grant,
            url,
            resolve=resolve,
            transact=transact,
            **kwargs,
        )
    except PluginNetworkDenied:
        return calls, None
    return calls, result


def _deny(grant, url, resolve=None):
    with pytest.raises(PluginNetworkDenied) as caught:
        plugin_network_exchange(
            grant,
            url,
            resolve=resolve or (lambda host, port: ["1.2.3.4"]),
            transact=lambda request: (_ for _ in ()).throw(AssertionError("dialed")),
        )
    return caught.value.code


def test_public_name_is_dialed_at_its_resolved_address() -> None:
    def resolve(host, port):
        assert (host, port) == ("api.example.com", 443)
        return ["1.2.3.4"]

    calls, result = _exchange(
        EXTERNAL,
        "https://api.example.com/v1",
        resolve,
        [PluginHttpResult(200, body=b"ok")],
    )
    assert result is not None
    assert result.body == b"ok"
    assert result.hops == 1
    assert calls[0].addresses == ("1.2.3.4",)
    assert calls[0].host == "api.example.com"
    assert calls[0].url == "https://api.example.com/v1"


def test_lookup_at_connection_refuses_a_private_address() -> None:
    def resolve(host, port):
        return ["127.0.0.1"]

    calls, result = _exchange(EXTERNAL, "https://api.example.com/v1", resolve, [])
    assert result is None
    assert calls == []


def test_mixed_lookup_and_mapped_private_address_are_refused() -> None:
    for answers in (["1.2.3.4", "10.0.0.5"], ["::ffff:10.0.0.5"], ["::ffff:169.254.169.254"]):
        calls, result = _exchange(
            EXTERNAL,
            "https://api.example.com/v1",
            lambda host, port, answers=answers: list(answers),
            [],
        )
        assert result is None
        assert calls == []


def test_redirect_is_checked_again_and_a_changed_lookup_stops_the_dial() -> None:
    answers = iter([["1.2.3.4"], ["127.0.0.1"]])

    def resolve(host, port):
        return next(answers)

    calls, result = _exchange(
        EXTERNAL,
        "https://api.example.com/start",
        resolve,
        [PluginHttpResult(302, {"Location": "/next"})],
    )
    assert result is None
    assert len(calls) == 1
    assert calls[0].addresses == ("1.2.3.4",)


def test_redirect_to_another_granted_public_host_is_resolved_on_that_hop() -> None:
    grant = {"external_hosts": ["api.example.com", "cdn.example.com"]}
    seen = []

    def resolve(host, port):
        seen.append(host)
        return ["1.2.3.4"] if host == "api.example.com" else ["8.8.8.8"]

    calls, result = _exchange(
        grant,
        "https://api.example.com/start",
        resolve,
        [
            PluginHttpResult(302, {"Location": "https://cdn.example.com/file"}),
            PluginHttpResult(200, body=b"file"),
        ],
    )
    assert result is not None and result.body == b"file"
    assert seen == ["api.example.com", "cdn.example.com"]
    assert calls[1].addresses == ("8.8.8.8",)


def test_redirect_off_the_grant_does_not_resolve_or_dial() -> None:
    seen = []

    def resolve(host, port):
        seen.append(host)
        return ["1.2.3.4"]

    calls, result = _exchange(
        EXTERNAL,
        "https://api.example.com/start",
        resolve,
        [PluginHttpResult(302, {"Location": "https://evil.example/steal"})],
    )
    assert result is None
    assert seen == ["api.example.com"]
    assert len(calls) == 1


def test_metadata_redirect_and_literal_are_refused() -> None:
    cases = [
        "http://169.254.169.254/latest/meta-data/",
        "http://[fd00:ec2::254]/",
        "http://metadata.google.internal/computeMetadata/v1/",
        "https://api.example.com/go",
    ]
    assert _deny(EXTERNAL, cases[0]) == "metadata_address"
    assert _deny(EXTERNAL, cases[1]) == "metadata_address"
    assert _deny(EXTERNAL, cases[2]) == "metadata_host"
    calls, result = _exchange(
        EXTERNAL,
        cases[3],
        lambda host, port: ["1.2.3.4"],
        [PluginHttpResult(302, {"Location": "http://169.254.169.254/latest/meta-data/"})],
    )
    assert result is None
    assert len(calls) == 1


def test_external_grant_does_not_cover_loopback_private_or_decimal_loopback() -> None:
    for url in (
        "http://127.0.0.1:9132/agent/command",
        "http://[::1]/agent/command",
        "http://10.1.2.3/admin",
        "http://2130706433/",
        "http://localhost/secret",
        "http://printer/status",
    ):
        assert _deny(EXTERNAL, url) in {"internal_not_granted", "internal_name", "metadata_address"}


def test_internal_grant_is_exact_and_does_not_use_dns() -> None:
    grant = {"internal_targets": ["127.0.0.1:9132", "10.1.2.3"]}
    resolved = []

    def resolve(host, port):
        resolved.append(host)
        return ["127.0.0.1"]

    calls, result = _exchange(
        grant,
        "http://127.0.0.1:9132/agent/command",
        resolve,
        [PluginHttpResult(200, body=b"local")],
    )
    assert result is not None
    assert calls[0].addresses == ("127.0.0.1",)
    assert resolved == []
    assert _deny(grant, "http://127.0.0.1/agent/command") == "internal_not_granted"
    assert _deny(grant, "http://10.1.2.4/") == "internal_not_granted"
    assert _deny(grant, "http://localhost/") == "internal_name"
    assert _deny(grant, "https://api.example.com/") == "destination_not_granted"
    calls, result = _exchange(
        grant,
        "http://2130706433:9132/agent/command",
        resolve,
        [PluginHttpResult(200, body=b"local")],
    )
    assert result is not None
    assert calls[0].addresses == ("127.0.0.1",)
    assert calls[0].url == "http://127.0.0.1:9132/agent/command"


def test_wide_metadata_and_wildcard_grants_are_rejected() -> None:
    for grant in (
        {"external_hosts": ["*"]},
        {"external_hosts": ["metadata.google.internal"]},
        {"internal_targets": ["0.0.0.0/0"]},
        {"internal_targets": ["169.254.169.254"]},
        {"internal_targets": ["fc00::/7"]},
        {"internal_targets": ["10.1.2.3/8"]},
        {"external_hosts": ["https://user:s3cret@api.example.com"]},
    ):
        with pytest.raises(PluginNetworkDenied) as caught:
            load_plugin_network_grant(grant)
        assert caught.value.code == "grant_invalid"
        assert "s3cret" not in str(caught.value)


def test_credential_headers_and_urls_do_not_cross_the_dial() -> None:
    calls, result = _exchange(
        EXTERNAL,
        "https://api.example.com/submit",
        lambda host, port: ["1.2.3.4"],
        [
            PluginHttpResult(307, {"Location": "/more"}),
            PluginHttpResult(200, body=b"done"),
        ],
        method="POST",
        headers={"Authorization": "Bearer session-secret", "Host": "127.0.0.1", "X-Job": "1"},
        body=b"payload",
    )
    assert result is not None and result.body == b"done"
    assert calls[0].body == b"payload"
    assert calls[1].method == "POST"
    assert calls[1].body == b"payload"
    rendered = repr(calls)
    assert "session-secret" not in rendered
    assert "Authorization" not in rendered
    assert calls[0].headers == (("X-Job", "1"),)
    with pytest.raises(PluginNetworkDenied) as caught:
        plugin_network_exchange(
            EXTERNAL,
            "https://user:s3cret@api.example.com/submit",
            resolve=lambda host, port: ["1.2.3.4"],
            transact=lambda request: PluginHttpResult(200),
        )
    assert caught.value.code == "credential_in_url"
    assert "s3cret" not in str(caught.value)
    calls, result = _exchange(
        EXTERNAL,
        "https://api.example.com/start",
        lambda host, port: ["1.2.3.4"],
        [PluginHttpResult(302, {"Location": "https://user:s3cret@api.example.com/next"})],
    )
    assert result is None
    assert len(calls) == 1
    assert "s3cret" not in repr(calls)


def test_redirect_limit_stops_before_another_dial() -> None:
    calls, result = _exchange(
        EXTERNAL,
        "https://api.example.com/start",
        lambda host, port: ["1.2.3.4"],
        [PluginHttpResult(302, {"Location": "/again"}) for _ in range(6)],
    )
    assert result is None
    assert len(calls) == 5


def test_socket_dials_the_pinned_address_and_closes_a_lied_peer() -> None:
    connects = []

    class Sock:
        def __init__(self) -> None:
            self.closed = False
            self.peer = ""

        def settimeout(self, timeout: float) -> None:
            return None

        def connect(self, address) -> None:
            connects.append(address)
            self.peer = address[0]

        def getpeername(self):
            return (self.peer, 443)

        def close(self) -> None:
            self.closed = True

    class Module:
        AF_INET = 2
        AF_INET6 = 10
        SOCK_STREAM = 1

        def socket(self, family, sock_type):
            return Sock()

    sock = connect_pinned(443, ("1.2.3.4",), socket_module=Module())
    assert connects == [("1.2.3.4", 443)]
    assert sock.closed is False

    class Liar(Sock):
        def getpeername(self):
            return ("127.0.0.1", 443)

    class LiarModule(Module):
        def socket(self, family, sock_type):
            return Liar()

    with pytest.raises(PluginNetworkDenied) as caught:
        connect_pinned(443, ("1.2.3.4",), socket_module=LiarModule())
    assert caught.value.code == "peer_not_pinned"
    with pytest.raises(PluginNetworkDenied) as named:
        connect_pinned(443, ("api.example.com",), socket_module=Module())
    assert named.value.code == "address_not_pinned"
    with pytest.raises(PluginNetworkDenied) as metadata:
        connect_pinned(80, ("169.254.169.254",), socket_module=object())
    assert metadata.value.code == "metadata_address"


def test_denial_codes_follow_the_lookup_and_the_grant() -> None:
    seen = []

    def resolve(host, port):
        seen.append(host)
        return ["10.0.0.5"]

    assert _deny(EXTERNAL, "https://api.example.com/v1", resolve) == "internal_address"
    assert seen == ["api.example.com"]
    assert _deny(EXTERNAL, "https://api.example.com/v1", lambda host, port: ["169.254.169.254"]) == (
        "metadata_address"
    )
    assert _deny(EXTERNAL, "https://evil.api.example.com/") == "destination_not_granted"
    assert _deny(EXTERNAL, "javascript:alert(1)") == "scheme_rejected"
    assert _deny(EXTERNAL, "http://1.2.3.4/") == "destination_not_granted"
    assert (
        _deny({"external_hosts": ["api.example.com:443"]}, "https://api.example.com:8443/")
        == "destination_not_granted"
    )
    lan = {"internal_targets": ["10.0.0.0/8"]}
    assert _deny(lan, "http://192.168.0.1/") == "internal_not_granted"
    calls, result = _exchange(
        lan,
        "http://10.9.9.9/status",
        lambda host, port: ["1.2.3.4"],
        [PluginHttpResult(200, body=b"lan")],
    )
    assert result is not None
    assert calls[0].addresses == ("10.9.9.9",)
    calls, result = _exchange(
        EXTERNAL,
        "https://api.example.com/start",
        lambda host, port: ["1.2.3.4"],
        [PluginHttpResult(302, {"Location": "javascript:alert(1)"})],
    )
    assert result is None
    assert len(calls) == 1
    assert "alert" not in calls[0].url
