from __future__ import annotations

import json

import pytest
from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PrivateKey

from sprawl_dm_seal import direct_message_aad, open_room_direct_message, seal_room_direct_message


def _public_bytes(private_key: X25519PrivateKey) -> bytes:
    from cryptography.hazmat.primitives import serialization

    return private_key.public_key().public_bytes(
        encoding=serialization.Encoding.Raw,
        format=serialization.PublicFormat.Raw,
    )


def test_room_direct_message_opens_for_both_people_and_hides_the_text() -> None:
    sender = X25519PrivateKey.generate()
    recipient = X25519PrivateKey.generate()
    secret = "meet me by the west stair"
    aad = direct_message_aad(
        room_id="room-1",
        sender_identity_id="sender-id",
        sender_participant_id="sender-1",
        recipient_participant_id="recipient-1",
    )
    envelope = seal_room_direct_message(
        plaintext=secret,
        recipient_public_keys={
            "sender-id": _public_bytes(sender),
            "recipient-id": _public_bytes(recipient),
        },
        aad=aad,
    )

    assert secret not in envelope
    parsed = json.loads(envelope)
    assert parsed["alg"] == "x25519_aesgcm_v1"
    assert "body" not in parsed
    assert open_room_direct_message(
        envelope=envelope,
        identity_id="recipient-id",
        private_key=recipient,
        aad=aad,
    ) == secret
    assert open_room_direct_message(
        envelope=envelope,
        identity_id="sender-id",
        private_key=sender,
        aad=aad,
    ) == secret


def test_room_direct_message_rejects_a_different_identity_or_room() -> None:
    recipient = X25519PrivateKey.generate()
    stranger = X25519PrivateKey.generate()
    aad = direct_message_aad(
        room_id="room-1",
        sender_identity_id="sender-id",
        sender_participant_id="sender-1",
        recipient_participant_id="recipient-1",
    )
    envelope = seal_room_direct_message(
        plaintext="private note",
        recipient_public_keys={"recipient-id": _public_bytes(recipient)},
        aad=aad,
    )
    with pytest.raises(ValueError, match="direct_message_not_for_identity"):
        open_room_direct_message(
            envelope=envelope,
            identity_id="stranger-id",
            private_key=stranger,
            aad=aad,
        )
    with pytest.raises(ValueError, match="direct_message_open_failed"):
        open_room_direct_message(
            envelope=envelope,
            identity_id="recipient-id",
            private_key=recipient,
            aad=direct_message_aad(
                room_id="other-room",
                sender_identity_id="sender-id",
                sender_participant_id="sender-1",
                recipient_participant_id="recipient-1",
            ),
        )
