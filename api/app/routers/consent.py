"""Consent capture and withdrawal."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.compliance.claims import (
    CONSENT_SECTIONS,
    CONSENT_VERSION,
    DISCLAIMERS,
    WITHDRAWAL_NOTICE,
    ConsentScope,
)
from app.config import get_settings
from app.db import get_session
from app.models import AuditAction
from app.routers.common import LoadedPatient
from app.schemas.consent import (
    ConsentFormOut,
    ConsentGrantRequest,
    ConsentOut,
    ConsentSectionOut,
)
from app.security.deps import CurrentStaff
from app.services import audit, consent_service

router = APIRouter(tags=["consent"])


@router.get("/consent/form", response_model=ConsentFormOut)
async def consent_form(staff: CurrentStaff) -> ConsentFormOut:
    """The consent copy to display, served from the central claims file.

    The UI never hardcodes this wording: serving it means a copy revision ships
    without a frontend release, and the version the patient saw is recorded.
    """
    settings = get_settings()
    return ConsentFormOut(
        version=CONSENT_VERSION,
        sections=[
            ConsentSectionOut(
                scope=section.scope,
                title=section.title,
                body=section.body,
                required=section.required,
            )
            for section in CONSENT_SECTIONS
        ],
        withdrawal_notice=WITHDRAWAL_NOTICE,
        disclaimer=DISCLAIMERS.primary,
        capture_notice=DISCLAIMERS.capture_notice,
        default_retention_days=settings.default_retention_days,
    )


@router.get("/patients/{patient_id}/consent", response_model=ConsentOut | None)
async def current_consent(
    patient: LoadedPatient,
    staff: CurrentStaff,
    session: Annotated[AsyncSession, Depends(get_session)],
) -> ConsentOut | None:
    consent = await consent_service.active_consent(session, patient.id)
    return ConsentOut.model_validate(consent) if consent else None


@router.post(
    "/patients/{patient_id}/consent",
    response_model=ConsentOut,
    status_code=status.HTTP_201_CREATED,
)
async def grant_consent(
    payload: ConsentGrantRequest,
    patient: LoadedPatient,
    request: Request,
    staff: CurrentStaff,
    session: Annotated[AsyncSession, Depends(get_session)],
) -> ConsentOut:
    """Record consent. Required scopes must be present or the request is refused."""
    required = {section.scope for section in CONSENT_SECTIONS if section.required}
    missing = required - set(payload.scopes)
    if missing:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=(
                "These permissions are required to proceed: "
                + ", ".join(sorted(scope.value for scope in missing))
            ),
        )

    consent = await consent_service.grant(
        session,
        patient_id=patient.id,
        scopes=payload.scopes,
        staff_id=staff.id,
        retention_days=payload.retention_days,
        evidence=payload.evidence,
    )

    await audit.record(
        session,
        action=AuditAction.consent_grant,
        actor_staff_id=staff.id,
        entity_type="consent",
        entity_id=consent.id,
        patient_id=patient.id,
        request=request,
        detail={
            "version": consent.version,
            "scopes": consent.scopes,
            "retention_days": consent.retention_days,
        },
    )
    return ConsentOut.model_validate(consent)


@router.delete("/patients/{patient_id}/consent", response_model=ConsentOut)
async def withdraw_consent(
    patient: LoadedPatient,
    request: Request,
    staff: CurrentStaff,
    session: Annotated[AsyncSession, Depends(get_session)],
) -> ConsentOut:
    """Withdraw the active consent.

    This stops future analysis immediately. It does not itself delete existing
    photographs — that is the erasure endpoint under /privacy, kept separate so a
    withdrawal is never mistaken for a deletion or vice versa.
    """
    consent = await consent_service.withdraw(
        session, patient_id=patient.id, staff_id=staff.id
    )
    if consent is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="This patient has no active consent to withdraw.",
        )

    await audit.record(
        session,
        action=AuditAction.consent_withdraw,
        actor_staff_id=staff.id,
        entity_type="consent",
        entity_id=consent.id,
        patient_id=patient.id,
        request=request,
    )
    return ConsentOut.model_validate(consent)


__all__ = ["ConsentScope", "router"]
