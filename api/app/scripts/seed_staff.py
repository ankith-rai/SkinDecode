"""Create the first admin staff account.

Run once after migrating:

    docker compose exec api python -m app.scripts.seed_staff

The password is read from `SEED_STAFF_PASSWORD` if set, and otherwise generated and
printed. It is printed exactly once and never stored in plaintext, so capture it
before closing the terminal.

Re-running is safe: an existing account with the same email is left untouched rather
than having its password reset, so this cannot be used to take over an account.
"""

from __future__ import annotations

import asyncio
import os
import secrets
import sys

from sqlalchemy import select

from app.db import dispose_engine, get_session_factory
from app.models import Staff, StaffRole
from app.security.passwords import hash_password, validate_password_policy

DEFAULT_EMAIL = "admin@skinsense.clinic"
DEFAULT_NAME = "Clinic Administrator"

# Note on the domain: `email_validator`, which backs Pydantic's EmailStr, rejects
# special-use domains — .local, .localhost, .test, .invalid, .arpa, .onion. An
# account seeded at `admin@clinic.local` therefore can never sign in, because the
# login request fails validation before it reaches the password check. Use a real
# TLD here even for a purely local account.


async def seed() -> int:
    email = os.environ.get("SEED_STAFF_EMAIL", DEFAULT_EMAIL).strip().lower()
    full_name = os.environ.get("SEED_STAFF_NAME", DEFAULT_NAME).strip()
    supplied_password = os.environ.get("SEED_STAFF_PASSWORD")
    password = supplied_password or secrets.token_urlsafe(18)

    try:
        validate_password_policy(password)
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1

    factory = get_session_factory()
    async with factory() as session:
        existing = await session.execute(select(Staff).where(Staff.email == email))
        if existing.scalar_one_or_none() is not None:
            print(f"Staff account {email} already exists — leaving it unchanged.")
            return 0

        session.add(
            Staff(
                email=email,
                full_name=full_name,
                password_hash=hash_password(password),
                role=StaffRole.admin,
                is_active=True,
            )
        )
        await session.commit()

    print("Created admin staff account:")
    print(f"  email:    {email}")
    if supplied_password:
        print("  password: (as supplied in SEED_STAFF_PASSWORD)")
    else:
        print(f"  password: {password}")
        print("\nStore this now — it is not shown again and cannot be recovered.")
    return 0


async def _run() -> int:
    """Seed and dispose inside a single event loop.

    Disposing the engine from a second `asyncio.run()` fails: the connection pool
    holds asyncpg connections bound to the loop that created them, so closing them
    from a different loop raises "attached to a different loop".
    """
    try:
        return await seed()
    finally:
        await dispose_engine()


def main() -> None:
    raise SystemExit(asyncio.run(_run()))


if __name__ == "__main__":
    main()
