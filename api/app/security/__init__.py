"""Security primitives: password hashing, tokens, envelope encryption, auth deps."""

from app.security.crypto import DecryptionError, SealedBlob, seal, sha256_hex, unseal
from app.security.jwt import (
    ACCESS_COOKIE_NAME,
    REFRESH_COOKIE_NAME,
    AccessTokenClaims,
    TokenError,
    create_access_token,
    decode_access_token,
    generate_refresh_token,
    hash_refresh_token,
)
from app.security.passwords import (
    WeakPasswordError,
    hash_password,
    needs_rehash,
    validate_password_policy,
    verify_password,
)

__all__ = [
    "ACCESS_COOKIE_NAME",
    "REFRESH_COOKIE_NAME",
    "AccessTokenClaims",
    "DecryptionError",
    "SealedBlob",
    "TokenError",
    "WeakPasswordError",
    "create_access_token",
    "decode_access_token",
    "generate_refresh_token",
    "hash_password",
    "hash_refresh_token",
    "needs_rehash",
    "seal",
    "sha256_hex",
    "unseal",
    "validate_password_policy",
    "verify_password",
]
