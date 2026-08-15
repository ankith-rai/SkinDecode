"""Password hashing.

Argon2id with the argon2-cffi defaults, which are the current OWASP-aligned
recommendation. `needs_rehash` lets parameters be raised later and applied
transparently on next login.
"""

from __future__ import annotations

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerifyMismatchError

_hasher = PasswordHasher()

MIN_PASSWORD_LENGTH = 12


class WeakPasswordError(ValueError):
    """Raised when a proposed password fails the minimum policy."""


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(password: str, password_hash: str) -> bool:
    """Constant-time-ish verification that never raises on a bad password."""
    try:
        return _hasher.verify(password_hash, password)
    except (VerifyMismatchError, InvalidHashError, ValueError):
        return False


def needs_rehash(password_hash: str) -> bool:
    try:
        return _hasher.check_needs_rehash(password_hash)
    except (InvalidHashError, ValueError):  # pragma: no cover - corrupt hash
        return True


def validate_password_policy(password: str) -> None:
    """Enforce a minimum length. Raises `WeakPasswordError` when too short.

    Length is the control that actually matters here; composition rules mostly
    push users toward predictable substitutions.
    """
    if len(password) < MIN_PASSWORD_LENGTH:
        raise WeakPasswordError(
            f"Password must be at least {MIN_PASSWORD_LENGTH} characters."
        )
