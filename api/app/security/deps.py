"""FastAPI authentication and authorization dependencies."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import Annotated

from fastapi import Depends, HTTPException, Request, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import get_session
from app.models import Staff, StaffRole
from app.security.jwt import ACCESS_COOKIE_NAME, TokenError, decode_access_token

CREDENTIALS_EXCEPTION = HTTPException(
    status_code=status.HTTP_401_UNAUTHORIZED,
    detail="Not authenticated",
    headers={"WWW-Authenticate": "Bearer"},
)


def extract_access_token(request: Request) -> str | None:
    """Prefer the httpOnly cookie; fall back to a bearer header for API clients.

    The browser app uses the cookie exclusively — tokens never reach client-side
    JavaScript — while the header path keeps scripted access and tests workable.
    """
    cookie = request.cookies.get(ACCESS_COOKIE_NAME)
    if cookie:
        return cookie

    header = request.headers.get("Authorization", "")
    scheme, _, credentials = header.partition(" ")
    if scheme.lower() == "bearer" and credentials:
        return credentials
    return None


async def get_current_staff(
    request: Request,
    session: Annotated[AsyncSession, Depends(get_session)],
) -> Staff:
    token = extract_access_token(request)
    if not token:
        raise CREDENTIALS_EXCEPTION

    try:
        claims = decode_access_token(token)
    except TokenError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=str(exc),
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc

    staff = await session.get(Staff, claims.staff_id)
    if staff is None or not staff.is_active:
        # Deactivated accounts must stop working immediately, even while their
        # signed access token is still within its lifetime.
        raise CREDENTIALS_EXCEPTION
    return staff


CurrentStaff = Annotated[Staff, Depends(get_current_staff)]


def require_roles(*roles: StaffRole) -> Callable[[Staff], Awaitable[Staff]]:
    """Dependency factory restricting a route to the given roles."""

    async def _guard(staff: CurrentStaff) -> Staff:
        if staff.role not in roles:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Your role does not permit this action.",
            )
        return staff

    return _guard


# Deletion, export, and purge are admin-only; capture and viewing are open to all
# active staff.
require_admin = require_roles(StaffRole.admin)
require_clinician = require_roles(StaffRole.admin, StaffRole.clinician)


def client_ip(request: Request) -> str | None:
    """Best-effort client IP for the audit log.

    X-Forwarded-For is only meaningful when a trusted reverse proxy sets it. On a
    clinic LAN with no proxy the direct peer address is the accurate value, so the
    header is used only when present.
    """
    forwarded = request.headers.get("X-Forwarded-For")
    if forwarded:
        return forwarded.split(",")[0].strip() or None
    return request.client.host if request.client else None


def user_agent(request: Request) -> str | None:
    agent = request.headers.get("User-Agent")
    return agent[:400] if agent else None
