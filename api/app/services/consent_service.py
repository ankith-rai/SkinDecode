"""Consent lookup and enforcement.

Analysis is gated on consent at the point of use, not at the UI. A scan request for
a patient without an active consent covering `analysis` is refused by the service
layer, so no client bug or direct API call can bypass it.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.compliance.claims import CONSENT_VERSION, ConsentScope
from app.config import get_settings
from app.models import Consent


class ConsentRequired(Exception):
    """Raised when an action needs a consent scope the patient has not granted."""

    def __init__(self, scope: ConsentScope) -> None:
        super().__init__(f"Patient has not granted the '{scope.value}' permission.")
        self.scope = scope


async def active_consent(session: AsyncSession, patient_id: uuid.UUID) -> Consent | None:
    """Most recent non-withdrawn consent for a patient, if any."""
    result = await session.execute(
        select(Consent)
        .where(Consent.patient_id == patient_id, Consent.withdrawn_at.is_(None))
        .order_by(Consent.granted_at.desc())
        .limit(1)
    )
    return result.scalar_one_or_none()


async def require_scope(
    session: AsyncSession, patient_id: uuid.UUID, scope: ConsentScope
) -> Consent:
    """Return the active consent, or raise `ConsentRequired`."""
    consent = await active_consent(session, patient_id)
    if consent is None or not consent.allows(scope):
        raise ConsentRequired(scope)
    return consent


async def grant(
    session: AsyncSession,
    *,
    patient_id: uuid.UUID,
    scopes: list[ConsentScope],
    staff_id: uuid.UUID | None,
    retention_days: int | None = None,
    evidence: dict[str, object] | None = None,
) -> Consent:
    """Record a new consent, superseding any previous active one.

    A fresh grant withdraws the prior record rather than editing it, so the history
    of what was permitted when stays intact.
    """
    settings = get_settings()

    previous = await active_consent(session, patient_id)
    if previous is not None:
        previous.withdraw(staff_id=staff_id)

    consent = Consent(
        patient_id=patient_id,
        version=CONSENT_VERSION,
        scopes=[scope.value for scope in scopes],
        granted_at=datetime.now(UTC),
        granted_by_staff_id=staff_id,
        retention_days=retention_days or settings.default_retention_days,
        evidence=dict(evidence or {}),
    )
    session.add(consent)
    await session.flush()
    return consent


async def withdraw(
    session: AsyncSession, *, patient_id: uuid.UUID, staff_id: uuid.UUID | None
) -> Consent | None:
    """Withdraw the active consent, if there is one."""
    consent = await active_consent(session, patient_id)
    if consent is None:
        return None
    consent.withdraw(staff_id=staff_id)
    await session.flush()
    return consent
