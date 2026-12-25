"""Solana login keys stay local. This module does not open a socket."""
from __future__ import annotations

import pytest

from sprawl_solana_wallet import (
    WalletError,
    b58decode,
    b58encode,
    bind_message,
    generate_wallet,
    keypair_from_secret,
    normalize_public_key,
    sign_challenge,
    verify_challenge,
    wallet_from_private_key,
)


def test_base58_round_trip() -> None:
    raw = b"\x00\x01" + bytes(range(30))
    assert b58decode(b58encode(raw)) == raw


def test_a_wallet_secret_opens_the_same_address() -> None:
    wallet = generate_wallet()
    again = wallet_from_private_key(keypair_from_secret(wallet["secret"]))
    assert again["address"] == wallet["address"]
    assert again["public_key"] == wallet["public_key"]
    assert normalize_public_key(wallet["address"]) == (wallet["public_key"], wallet["address"])
    assert normalize_public_key(wallet["public_key"]) == (wallet["public_key"], wallet["address"])
    seed = b58encode(b58decode(wallet["secret"])[:32])
    assert wallet_from_private_key(keypair_from_secret(seed))["address"] == wallet["address"]


def test_a_mismatched_secret_is_refused() -> None:
    one = generate_wallet()
    two = generate_wallet()
    mixed = b58encode(b58decode(one["secret"])[:32] + b58decode(two["address"]))
    with pytest.raises(WalletError):
        keypair_from_secret(mixed)
    with pytest.raises(WalletError):
        normalize_public_key("not-a-wallet")


def test_a_bind_message_verifies_once() -> None:
    wallet = generate_wallet()
    message = bind_message("Ada Lovelace", wallet["address"], "nonce")
    assert message == f"cyberspace-wallet-bind-v1\nAda Lovelace\n{wallet['address']}\nnonce"
    signature = sign_challenge(keypair_from_secret(wallet["secret"]), message)
    verify_challenge(wallet["public_key"], message, signature)
    with pytest.raises(WalletError):
        verify_challenge(wallet["public_key"], message + "x", signature)
