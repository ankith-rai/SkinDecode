"""Privacy operations: export, erasure, and retention purge.

All three are admin-only. Erasure and purge are irreversible, so they are kept on
their own prefix rather than mixed in with routine patient endpoints — an accidental
call should not be one character away from a read.
"""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import get_session
from app.models import Staff
from app.routers.common import LoadedPatient
from app.security.deps import require_admin
from app.services import privacy_service, retention

router = APIRouter(prefix="/privacy", tags=["privacy"])

AdminStaff = Annotated[Staff, Depends(require_admin)]


@router.get("/patients/{patient_id}/export")
async def export_patient_data(
    patient: LoadedPatient,
    request: Request,
    staff: AdminStaff,
    session: Annotated[AsyncSession, Depends(get_session)],
) -> dict[str, Any]:
    """Everything held about a patient, as structured JSON.

    Photographs are referenced rather than embedded, so an export cannot become an
    unprotected copy of someone's face.
    """
    return await privacy_service.export_patient(
        session, patient=patient, staff_id=staff.id, request=request
    )


@router.delete("/patients/{patient_id}")
async def erase_patient_data(
    patient: LoadedPatient,
    request: Request,
    staff: AdminStaff,
    session: Annotated[AsyncSession, Depends(get_session)],
) -> dict[str, Any]:
    """Delete a patient's records and every stored image belonging to them.

    Audit entries survive, retaining the patient id, so the deletion stays provable.
    """
    result = await privacy_service.erase_patient(
        session, patient=patient, staff_id=staff.id, request=request
    )
    return {
        "patient_id": str(result.patient_id),
        "scans_deleted": result.scans_deleted,
        "objects_deleted": result.objects_deleted,
        "storage_failures": result.storage_failures,
        "detail": (
            "Patient records and stored images were deleted. Audit entries recording "
            "the deletion have been retained."
        ),
    }


@router.post("/retention/purge")
async def run_retention_purge(
    staff: AdminStaff,
    session: Annotated[AsyncSession, Depends(get_session)],
) -> dict[str, Any]:
    """Delete stored images whose retention window has passed.

    Exposed as an endpoint so it can be driven by whatever scheduler the clinic has —
    cron, a systemd timer, or a manual click — without needing a separate worker.
    """
    result = await retention.purge_expired(session)
    return {
        "scans_purged": result.scans_purged,
        "objects_deleted": result.objects_deleted,
        "failures": result.failures,
    }
