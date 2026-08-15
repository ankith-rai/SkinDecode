"""Envelope encryption round trips and failure modes."""

from __future__ import annotations

import pytest

from app.security.crypto import DecryptionError, seal, sha256_hex, unseal

PAYLOAD = b"pretend this is a JPEG of someone's face" * 64
KEY = "patients/abc/scans/def/original.enc"


def test_round_trip_recovers_plaintext() -> None:
    sealed = seal(PAYLOAD, aad=KEY)
    recovered = unseal(sealed.ciphertext, sealed.wrapped_key, sealed.nonce, aad=KEY)
    assert recovered == PAYLOAD


def test_ciphertext_is_not_plaintext() -> None:
    sealed = seal(PAYLOAD, aad=KEY)
    assert PAYLOAD not in sealed.ciphertext


def test_digest_is_of_plaintext() -> None:
    """The stored hash must describe the original, for integrity and deduplication."""
    sealed = seal(PAYLOAD, aad=KEY)
    assert sealed.sha256 == sha256_hex(PAYLOAD)
    assert sealed.size_bytes == len(PAYLOAD)


def test_each_seal_uses_fresh_key_material() -> None:
    """Per-object keys mean one compromised object never exposes another."""
    first = seal(PAYLOAD, aad=KEY)
    second = seal(PAYLOAD, aad=KEY)
    assert first.nonce != second.nonce
    assert first.wrapped_key != second.wrapped_key
    assert first.ciphertext != second.ciphertext


def test_wrong_storage_key_fails_to_decrypt() -> None:
    """Binding to the storage key stops an object being read under another record."""
    sealed = seal(PAYLOAD, aad=KEY)
    with pytest.raises(DecryptionError):
        unseal(
            sealed.ciphertext,
            sealed.wrapped_key,
            sealed.nonce,
            aad="patients/other/scans/xyz/original.enc",
        )


def test_tampered_ciphertext_is_rejected() -> None:
    sealed = seal(PAYLOAD, aad=KEY)
    corrupted = bytearray(sealed.ciphertext)
    corrupted[10] ^= 0xFF
    with pytest.raises(DecryptionError):
        unseal(bytes(corrupted), sealed.wrapped_key, sealed.nonce, aad=KEY)


def test_tampered_wrapped_key_is_rejected() -> None:
    sealed = seal(PAYLOAD, aad=KEY)
    corrupted = bytearray(sealed.wrapped_key)
    corrupted[-1] ^= 0xFF
    with pytest.raises(DecryptionError):
        unseal(sealed.ciphertext, bytes(corrupted), sealed.nonce, aad=KEY)


def test_malformed_wrapped_key_is_rejected() -> None:
    sealed = seal(PAYLOAD, aad=KEY)
    with pytest.raises(DecryptionError):
        unseal(sealed.ciphertext, b"short", sealed.nonce, aad=KEY)
