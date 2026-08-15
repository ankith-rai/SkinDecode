"""Audit logging.

Call `record()` for every action that reads or writes patient data. The row is
added to the caller's session and committed with it, so an audited action and its
audit entry either both land or both roll back.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Any

from fastapi import Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import AuditAction, AuditLog
from app.security.deps import client_ip, user_agent

# Keys that must never be written into `detail`, as a defence against a caller
# passing through a request body wholesale.
_FORBIDDEN_DETAIL_KEYS = frozenset(
    {
        "password",
        "password_hash",
        "token",
        "access_token",
        "refresh_token",
        "image",
        "image_bytes",
        "narrative_text",
        "signature",
    }
)


def _scrub(detail: dict[str, Any] | None) -> dict[str, Any]:
    if not detail:
        return {}
    return {
        key: value
        for key, value in detail.items()
        if key.lower() not in _FORBIDDEN_DETAIL_KEYS
    }


async def record(
    session: AsyncSession,
    *,
    action: AuditAction,
    actor_staff_id: uuid.UUID | None = None,
    entity_type: str | None = None,
    entity_id: uuid.UUID | None = None,
    patient_id: uuid.UUID | None = None,
    request: Request | None = None,
    succeeded: bool = True,
    detail: dict[str, Any] | None = None,
) -> AuditLog:
    """Append an audit entry to the current transaction."""
    entry = AuditLog(
        at=datetime.now(UTC),
        actor_staff_id=actor_staff_id,
        action=action,
        succeeded=succeeded,
        entity_type=entity_type,
        entity_id=entity_id,
        patient_id=patient_id,
        ip_address=client_ip(request) if request else None,
        user_agent=user_agent(request) if request else None,
        detail=_scrub(detail),
    )
    session.add(entry)
    # Flush so the row exists even if the caller later only reads.
    await session.flush()
    return entry
