"""Envelope encryption for stored images.

Every image object gets a fresh 256-bit data-encryption key (DEK). The DEK
encrypts the bytes with AES-256-GCM; the DEK itself is then encrypted ("wrapped")
under the configured master key and stored next to the object reference in the
database. Object storage only ever holds ciphertext.

Why envelope encryption rather than encrypting directly with the master key:
rotating or compromising a single object's key does not affect any other object,
and the master key can later move into a KMS without re-encrypting stored images.

The storage key is passed as additional authenticated data, which binds each
ciphertext to its location. Moving an object to a different key makes it fail to
decrypt rather than silently decoding under another patient's record.
"""

from __future__ import annotations

import hashlib
import os
from dataclasses import dataclass

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from app.config import get_settings

DEK_SIZE = 32   # AES-256
NONCE_SIZE = 12  # GCM standard


class DecryptionError(Exception):
    """Raised when ciphertext fails authentication or cannot be decrypted."""


@dataclass(frozen=True, slots=True)
class SealedBlob:
    """Everything needed to store an encrypted object and later recover it."""

    ciphertext: bytes
    wrapped_key: bytes
    nonce: bytes
    sha256: str
    size_bytes: int


def _master_cipher() -> AESGCM:
    return AESGCM(get_settings().master_key_bytes)


def seal(plaintext: bytes, *, aad: str | None = None) -> SealedBlob:
    """Encrypt `plaintext` under a fresh data key wrapped by the master key.

    `aad` should be the storage key the ciphertext will be written to.
    `sha256` is of the *plaintext*, for integrity checks and duplicate detection.
    """
    dek = os.urandom(DEK_SIZE)
    blob_nonce = os.urandom(NONCE_SIZE)
    associated = aad.encode() if aad else None

    ciphertext = AESGCM(dek).encrypt(blob_nonce, plaintext, associated)

    wrap_nonce = os.urandom(NONCE_SIZE)
    wrapped = wrap_nonce + _master_cipher().encrypt(wrap_nonce, dek, associated)

    return SealedBlob(
        ciphertext=ciphertext,
        wrapped_key=wrapped,
        nonce=blob_nonce,
        sha256=hashlib.sha256(plaintext).hexdigest(),
        size_bytes=len(plaintext),
    )


def unseal(
    ciphertext: bytes,
    wrapped_key: bytes,
    nonce: bytes,
    *,
    aad: str | None = None,
) -> bytes:
    """Recover plaintext. Raises `DecryptionError` on any authentication failure."""
    if len(wrapped_key) <= NONCE_SIZE:
        raise DecryptionError("wrapped key is malformed")

    associated = aad.encode() if aad else None
    wrap_nonce, wrapped_dek = wrapped_key[:NONCE_SIZE], wrapped_key[NONCE_SIZE:]

    try:
        dek = _master_cipher().decrypt(wrap_nonce, wrapped_dek, associated)
        return AESGCM(dek).decrypt(nonce, ciphertext, associated)
    except InvalidTag as exc:
        # Wrong master key, tampered ciphertext, or an object moved between keys.
        raise DecryptionError("image could not be decrypted or failed integrity check") from exc


def sha256_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()
