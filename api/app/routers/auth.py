"""Staff authentication.

Tokens are delivered as httpOnly cookies so browser JavaScript never holds them,
and echoed in the response body for scripted clients. Refresh tokens rotate on every
use; presenting an already-rotated token is treated as theft and revokes the whole
family for that staff member.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.db import get_session
from app.models import AuditAction, RefreshToken, Staff
from app.schemas.auth import LoginRequest, LoginResponse, StaffOut
from app.security.deps import CurrentStaff, client_ip, user_agent
from app.security.jwt import (
    ACCESS_COOKIE_NAME,
    REFRESH_COOKIE_NAME,
    create_access_token,
    generate_refresh_token,
    hash_refresh_token,
)
from app.security.passwords import hash_password, needs_rehash, verify_password
from app.services import audit

router = APIRouter(prefix="/auth", tags=["auth"])

# Lockout policy: brief, automatic, and long enough to make guessing impractical.
MAX_FAILED_ATTEMPTS = 5
LOCKOUT_MINUTES = 15

_INVALID_CREDENTIALS = HTTPException(
    status_code=status.HTTP_401_UNAUTHORIZED,
    detail="Email or password is incorrect.",
)


@router.post("/login", response_model=LoginResponse)
async def login(
    payload: LoginRequest,
    request: Request,
    response: Response,
    session: Annotated[AsyncSession, Depends(get_session)],
) -> LoginResponse:
    result = await session.execute(select(Staff).where(Staff.email == payload.email.lower()))
    staff = result.scalar_one_or_none()

    if staff is None:
        # Still hash to keep the response time similar whether or not the account
        # exists, so timing does not reveal which emails are registered.
        hash_password(payload.password)
        await audit.record(
            session,
            action=AuditAction.login_failure,
            request=request,
            succeeded=False,
            detail={"reason": "unknown_account"},
        )
        await session.commit()
        raise _INVALID_CREDENTIALS

    now = datetime.now(UTC)
    if staff.locked_until is not None and staff.locked_until > now:
        await audit.record(
            session,
            action=AuditAction.login_failure,
            actor_staff_id=staff.id,
            request=request,
            succeeded=False,
            detail={"reason": "locked"},
        )
        await session.commit()
        raise HTTPException(
            status_code=status.HTTP_423_LOCKED,
            detail="Too many failed attempts. Try again shortly.",
        )

    if not staff.is_active:
        await audit.record(
            session,
            action=AuditAction.login_failure,
            actor_staff_id=staff.id,
            request=request,
            succeeded=False,
            detail={"reason": "inactive"},
        )
        await session.commit()
        raise _INVALID_CREDENTIALS

    if not verify_password(payload.password, staff.password_hash):
        staff.failed_login_count += 1
        if staff.failed_login_count >= MAX_FAILED_ATTEMPTS:
            staff.locked_until = now + timedelta(minutes=LOCKOUT_MINUTES)
            staff.failed_login_count = 0
        await audit.record(
            session,
            action=AuditAction.login_failure,
            actor_staff_id=staff.id,
            request=request,
            succeeded=False,
            detail={"reason": "bad_password"},
        )
        # Commit before raising: the dependency rolls back on exception, which would
        # otherwise discard the attempt counter and defeat the lockout entirely.
        await session.commit()
        raise _INVALID_CREDENTIALS

    # Transparently upgrade the hash if the cost parameters have been raised.
    if needs_rehash(staff.password_hash):
        staff.password_hash = hash_password(payload.password)

    staff.failed_login_count = 0
    staff.locked_until = None
    staff.last_login_at = now

    access_token, access_expires = create_access_token(staff_id=staff.id, role=staff.role.value)
    refresh_plain, refresh_hash, refresh_expires = generate_refresh_token()
    session.add(
        RefreshToken(
            staff_id=staff.id,
            token_hash=refresh_hash,
            expires_at=refresh_expires,
            user_agent=user_agent(request),
            ip_address=client_ip(request),
        )
    )

    _set_auth_cookies(response, access_token, refresh_plain)
    await audit.record(
        session, action=AuditAction.login_success, actor_staff_id=staff.id, request=request
    )

    return LoginResponse(
        staff=StaffOut.model_validate(staff),
        access_token=access_token,
        access_token_expires_at=access_expires,
    )


@router.post("/refresh", response_model=LoginResponse)
async def refresh(
    request: Request,
    response: Response,
    session: Annotated[AsyncSession, Depends(get_session)],
) -> LoginResponse:
    presented = request.cookies.get(REFRESH_COOKIE_NAME)
    if not presented:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="No refresh token presented."
        )

    result = await session.execute(
        select(RefreshToken).where(RefreshToken.token_hash == hash_refresh_token(presented))
    )
    token = result.scalar_one_or_none()
    now = datetime.now(UTC)

    if token is None or token.expires_at <= now:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="Refresh token is not valid."
        )

    if token.revoked_at is not None:
        # A revoked token being presented means it was captured. Revoke everything
        # for this staff member and force a fresh sign-in.
        await _revoke_all(session, token.staff_id, now)
        await audit.record(
            session,
            action=AuditAction.token_refresh,
            actor_staff_id=token.staff_id,
            request=request,
            succeeded=False,
            detail={"reason": "reused_revoked_token"},
        )
        await session.commit()
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Session was invalidated. Please sign in again.",
        )

    staff = await session.get(Staff, token.staff_id)
    if staff is None or not staff.is_active:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="Account is not active."
        )

    access_token, access_expires = create_access_token(staff_id=staff.id, role=staff.role.value)
    new_plain, new_hash, new_expires = generate_refresh_token()
    replacement = RefreshToken(
        staff_id=staff.id,
        token_hash=new_hash,
        expires_at=new_expires,
        user_agent=user_agent(request),
        ip_address=client_ip(request),
    )
    session.add(replacement)
    await session.flush()

    token.revoked_at = now
    token.replaced_by_id = replacement.id

    _set_auth_cookies(response, access_token, new_plain)
    await audit.record(
        session, action=AuditAction.token_refresh, actor_staff_id=staff.id, request=request
    )

    return LoginResponse(
        staff=StaffOut.model_validate(staff),
        access_token=access_token,
        access_token_expires_at=access_expires,
    )


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
async def logout(
    request: Request,
    response: Response,
    staff: CurrentStaff,
    session: Annotated[AsyncSession, Depends(get_session)],
) -> None:
    presented = request.cookies.get(REFRESH_COOKIE_NAME)
    if presented:
        result = await session.execute(
            select(RefreshToken).where(RefreshToken.token_hash == hash_refresh_token(presented))
        )
        token = result.scalar_one_or_none()
        if token is not None and token.revoked_at is None:
            token.revoked_at = datetime.now(UTC)

    response.delete_cookie(ACCESS_COOKIE_NAME, path="/")
    response.delete_cookie(REFRESH_COOKIE_NAME, path="/")
    await audit.record(
        session, action=AuditAction.logout, actor_staff_id=staff.id, request=request
    )


@router.get("/me", response_model=StaffOut)
async def me(staff: CurrentStaff) -> StaffOut:
    return StaffOut.model_validate(staff)


def _set_auth_cookies(response: Response, access_token: str, refresh_token: str) -> None:
    settings = get_settings()
    secure = settings.is_production
    response.set_cookie(
        ACCESS_COOKIE_NAME,
        access_token,
        max_age=settings.access_token_ttl_minutes * 60,
        httponly=True,
        secure=secure,
        samesite="strict",
        path="/",
    )
    response.set_cookie(
        REFRESH_COOKIE_NAME,
        refresh_token,
        max_age=settings.refresh_token_ttl_days * 24 * 3600,
        httponly=True,
        secure=secure,
        samesite="strict",
        path="/",
    )


async def _revoke_all(session: AsyncSession, staff_id: object, now: datetime) -> None:
    result = await session.execute(
        select(RefreshToken).where(
            RefreshToken.staff_id == staff_id, RefreshToken.revoked_at.is_(None)
        )
    )
    for token in result.scalars().all():
        token.revoked_at = now
