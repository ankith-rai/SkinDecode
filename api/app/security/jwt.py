"""Access and refresh token handling.

Access tokens are short-lived signed JWTs. Refresh tokens are opaque random
strings — only their SHA-256 hash is stored, so a database leak yields nothing
usable — and they rotate on every use. A reused (already-rotated) refresh token
signals theft and revokes the whole family.
"""

from __future__ import annotations

import hashlib
import secrets
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

import jwt

from app.config import get_settings

ALGORITHM = "HS256"
REFRESH_TOKEN_BYTES = 32

ACCESS_COOKIE_NAME = "skinsense_access"
REFRESH_COOKIE_NAME = "skinsense_refresh"


class TokenError(Exception):
    """Raised when a token is missing, malformed, expired, or of the wrong type."""


@dataclass(frozen=True, slots=True)
class AccessTokenClaims:
    staff_id: uuid.UUID
    role: str
    expires_at: datetime


def create_access_token(*, staff_id: uuid.UUID, role: str) -> tuple[str, datetime]:
    settings = get_settings()
    now = datetime.now(UTC)
    expires_at = now + timedelta(minutes=settings.access_token_ttl_minutes)
    payload = {
        "sub": str(staff_id),
        "role": role,
        "typ": "access",
        "iat": int(now.timestamp()),
        "exp": int(expires_at.timestamp()),
        "jti": secrets.token_urlsafe(16),
    }
    token = jwt.encode(payload, settings.jwt_secret, algorithm=ALGORITHM)
    return token, expires_at


def decode_access_token(token: str) -> AccessTokenClaims:
    settings = get_settings()
    try:
        payload = jwt.decode(
            token,
            settings.jwt_secret,
            algorithms=[ALGORITHM],
            options={"require": ["exp", "sub", "typ"]},
        )
    except jwt.ExpiredSignatureError as exc:
        raise TokenError("access token has expired") from exc
    except jwt.InvalidTokenError as exc:
        raise TokenError("access token is invalid") from exc

    if payload.get("typ") != "access":
        raise TokenError("token is not an access token")

    try:
        staff_id = uuid.UUID(str(payload["sub"]))
    except ValueError as exc:
        raise TokenError("access token subject is not a valid id") from exc

    return AccessTokenClaims(
        staff_id=staff_id,
        role=str(payload.get("role", "")),
        expires_at=datetime.fromtimestamp(int(payload["exp"]), tz=UTC),
    )


def generate_refresh_token() -> tuple[str, str, datetime]:
    """Return `(plaintext, hash, expires_at)`. Only the hash is ever persisted."""
    settings = get_settings()
    plaintext = secrets.token_urlsafe(REFRESH_TOKEN_BYTES)
    expires_at = datetime.now(UTC) + timedelta(days=settings.refresh_token_ttl_days)
    return plaintext, hash_refresh_token(plaintext), expires_at


def hash_refresh_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()
