"""Patient profile management."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request, status
from sqlalchemy import exists, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import get_session
from app.models import AuditAction, Consent, Patient, Scan
from app.routers.common import LoadedPatient
from app.schemas.patient import PatientCreate, PatientListItem, PatientOut, PatientUpdate
from app.security.deps import CurrentStaff
from app.services import audit

router = APIRouter(prefix="/patients", tags=["patients"])


@router.get("", response_model=list[PatientListItem])
async def list_patients(
    staff: CurrentStaff,
    session: Annotated[AsyncSession, Depends(get_session)],
    search: Annotated[str | None, Query(max_length=200)] = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> list[PatientListItem]:
    """Patient list with scan counts and consent status for the clinic view."""
    has_active_consent = (
        exists()
        .where(Consent.patient_id == Patient.id, Consent.withdrawn_at.is_(None))
        .label("has_active_consent")
    )

    statement = (
        select(
            Patient,
            func.count(Scan.id).label("scan_count"),
            func.max(Scan.captured_at).label("last_scan_at"),
            has_active_consent,
        )
        .outerjoin(Scan, Scan.patient_id == Patient.id)
        .group_by(Patient.id)
        .order_by(Patient.created_at.desc())
        .limit(limit)
        .offset(offset)
    )

    if search:
        pattern = f"%{search.strip()}%"
        statement = statement.where(
            or_(Patient.display_name.ilike(pattern), Patient.clinic_reference.ilike(pattern))
        )

    result = await session.execute(statement)
    return [
        PatientListItem(
            **PatientOut.model_validate(patient).model_dump(),
            scan_count=scan_count or 0,
            last_scan_at=last_scan_at,
            has_active_consent=bool(consent_flag),
        )
        for patient, scan_count, last_scan_at, consent_flag in result.all()
    ]


@router.post("", response_model=PatientOut, status_code=status.HTTP_201_CREATED)
async def create_patient(
    payload: PatientCreate,
    request: Request,
    staff: CurrentStaff,
    session: Annotated[AsyncSession, Depends(get_session)],
) -> PatientOut:
    patient = Patient(
        display_name=payload.display_name,
        clinic_reference=payload.clinic_reference,
        date_of_birth=payload.date_of_birth,
        fitzpatrick_type=payload.fitzpatrick_type,
        created_by_staff_id=staff.id,
    )
    session.add(patient)
    await session.flush()

    await audit.record(
        session,
        action=AuditAction.patient_create,
        actor_staff_id=staff.id,
        entity_type="patient",
        entity_id=patient.id,
        patient_id=patient.id,
        request=request,
    )
    return PatientOut.model_validate(patient)


@router.get("/{patient_id}", response_model=PatientOut)
async def get_patient(
    patient: LoadedPatient,
    request: Request,
    staff: CurrentStaff,
    session: Annotated[AsyncSession, Depends(get_session)],
) -> PatientOut:
    await audit.record(
        session,
        action=AuditAction.patient_view,
        actor_staff_id=staff.id,
        entity_type="patient",
        entity_id=patient.id,
        patient_id=patient.id,
        request=request,
    )
    return PatientOut.model_validate(patient)


@router.patch("/{patient_id}", response_model=PatientOut)
async def update_patient(
    payload: PatientUpdate,
    patient: LoadedPatient,
    request: Request,
    staff: CurrentStaff,
    session: Annotated[AsyncSession, Depends(get_session)],
) -> PatientOut:
    changed = payload.model_dump(exclude_unset=True)
    for field, value in changed.items():
        setattr(patient, field, value)

    await audit.record(
        session,
        action=AuditAction.patient_update,
        actor_staff_id=staff.id,
        entity_type="patient",
        entity_id=patient.id,
        patient_id=patient.id,
        request=request,
        # Field names only — never the values, which are patient data.
        detail={"fields": sorted(changed)},
    )
    return PatientOut.model_validate(patient)
