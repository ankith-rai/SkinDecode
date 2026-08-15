"""Privacy operations: subject access export and erasure.

These are the endpoints that make the privacy promises in the consent copy real.
Both are admin-only and both are audited.

Erasure deletes the patient record — which cascades to consents, scans, metrics,
overlays, and reports — and every object under the patient's storage prefix. Audit
rows deliberately survive, retaining the patient id, so the clinic can still prove
*that* an erasure happened and when. That is the standard reconciliation between an
erasure right and an audit obligation: the record of the deletion is not itself
patient content.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from fastapi import Request
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models import AuditAction, Consent, Patient, Scan
from app.services import audit
from app.services.presenter import scan_to_schema
from app.storage.base import ObjectStore, ObjectStoreError, patient_prefix
from app.storage.s3 import get_object_store


@dataclass(frozen=True, slots=True)
class ErasureResult:
    patient_id: uuid.UUID
    objects_deleted: int
    scans_deleted: int
    storage_failures: int


async def export_patient(
    session: AsyncSession,
    *,
    patient: Patient,
    staff_id: uuid.UUID | None,
    request: Request | None = None,
) -> dict[str, Any]:
    """Everything held about a patient, as structured data.

    Photographs are referenced but not embedded: they are served through the
    authenticated image endpoint so that an export cannot become an unprotected copy
    of someone's face.
    """
    scans_result = await session.execute(
        select(Scan)
        .options(
            selectinload(Scan.metrics),
            selectinload(Scan.overlays),
            selectinload(Scan.report),
        )
        .where(Scan.patient_id == patient.id)
        .order_by(Scan.captured_at.asc())
    )
    scans = list(scans_result.scalars().all())

    consents_result = await session.execute(
        select(Consent).where(Consent.patient_id == patient.id).order_by(Consent.granted_at)
    )

    payload: dict[str, Any] = {
        "exported_at": datetime.now(UTC).isoformat(),
        "patient": {
            "id": str(patient.id),
            "display_name": patient.display_name,
            "clinic_reference": patient.clinic_reference,
            "date_of_birth": patient.date_of_birth.isoformat()
            if patient.date_of_birth
            else None,
            "fitzpatrick_type": patient.fitzpatrick_type,
            "created_at": patient.created_at.isoformat(),
        },
        "consents": [
            {
                "id": str(consent.id),
                "version": consent.version,
                "scopes": consent.scopes,
                "retention_days": consent.retention_days,
                "granted_at": consent.granted_at.isoformat(),
                "withdrawn_at": consent.withdrawn_at.isoformat()
                if consent.withdrawn_at
                else None,
            }
            for consent in consents_result.scalars().all()
        ],
        "scans": [
            scan_to_schema(scan).model_dump(mode="json")
            for scan in scans
            if scan.status.value == "complete"
        ],
        "reports": [
            {
                "scan_id": str(scan.id),
                "narrative": scan.report.narrative_text,
                "provider": scan.report.narrative_provider,
                "suggestions": scan.report.suggestions,
                "generated_at": scan.report.generated_at.isoformat(),
            }
            for scan in scans
            if scan.report is not None
        ],
        "stored_photographs": [
            {
                "scan_id": str(scan.id),
                "captured_at": scan.captured_at.isoformat(),
                "retrieve_via": f"/scans/{scan.id}/image",
            }
            for scan in scans
            if scan.image_retained
        ],
    }

    await audit.record(
        session,
        action=AuditAction.patient_export,
        actor_staff_id=staff_id,
        entity_type="patient",
        entity_id=patient.id,
        patient_id=patient.id,
        request=request,
        detail={"scans": len(scans)},
    )
    return payload


async def erase_patient(
    session: AsyncSession,
    *,
    patient: Patient,
    staff_id: uuid.UUID | None,
    request: Request | None = None,
    store: ObjectStore | None = None,
) -> ErasureResult:
    """Delete a patient's records and every stored object belonging to them."""
    object_store = store or get_object_store()
    patient_id = patient.id

    scans_result = await session.execute(
        select(Scan.id).where(Scan.patient_id == patient_id)
    )
    scan_count = len(list(scans_result.scalars().all()))

    deleted = 0
    failures = 0
    try:
        # A single prefix delete covers the original photos, overlays, and any
        # consent signatures — which is why keys are patient-prefixed.
        deleted = await object_store.delete_prefix(patient_prefix(patient_id))
    except ObjectStoreError:
        failures = 1

    await audit.record(
        session,
        action=AuditAction.patient_delete,
        actor_staff_id=staff_id,
        entity_type="patient",
        entity_id=patient_id,
        patient_id=patient_id,
        request=request,
        succeeded=failures == 0,
        detail={
            "scans_deleted": scan_count,
            "objects_deleted": deleted,
            "storage_failures": failures,
        },
    )

    # Cascades to consents, scans, metrics, overlays, and reports.
    await session.delete(patient)
    await session.flush()

    return ErasureResult(
        patient_id=patient_id,
        objects_deleted=deleted,
        scans_deleted=scan_count,
        storage_failures=failures,
    )
