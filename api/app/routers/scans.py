"""Scan capture and image retrieval."""

from __future__ import annotations

import logging
from typing import Annotated

from fastapi import (
    APIRouter,
    Depends,
    File,
    HTTPException,
    Query,
    Request,
    Response,
    UploadFile,
    status,
)
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.analysis.pipeline import FaceDetectionUnavailable
from app.compliance.claims import MetricKey
from app.config import get_settings
from app.db import get_session
from app.models import AuditAction, Overlay, Scan, ScanStatus
from app.routers.common import LoadedPatient, LoadedScan
from app.schemas.scan import ScanListItem, ScanOut
from app.security.crypto import DecryptionError, unseal
from app.security.deps import CurrentStaff
from app.services import audit, presenter
from app.services.consent_service import ConsentRequired
from app.services.scan_service import ScanRejected, create_scan
from app.storage.base import ObjectNotFoundError, ObjectStoreError
from app.storage.s3 import get_object_store

router = APIRouter(tags=["scans"])

logger = logging.getLogger(__name__)

# Read the upload in bounded chunks so an oversized body is refused before it is
# buffered in full.
_CHUNK_SIZE = 256 * 1024


@router.post(
    "/patients/{patient_id}/scans",
    response_model=ScanOut,
    status_code=status.HTTP_201_CREATED,
)
async def create_patient_scan(
    patient: LoadedPatient,
    request: Request,
    staff: CurrentStaff,
    session: Annotated[AsyncSession, Depends(get_session)],
    photo: Annotated[UploadFile, File(description="Face photograph to analyse")],
) -> ScanOut:
    """Analyse a photograph and return the scan with its scores and caveats."""
    image_bytes = await _read_capped(photo)

    try:
        scan, _report = await create_scan(
            session,
            patient=patient,
            staff=staff,
            image_bytes=image_bytes,
            request=request,
        )
    except ConsentRequired as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc
    except FaceDetectionUnavailable as exc:
        # 503, not 422: the request was fine and retaking the photo cannot help.
        logger.error("Face detection is unusable on this server: %s", exc)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=(
                "Face detection is not working on this server, so the photo could not "
                "be analysed. This is a server problem, not a problem with the "
                "photograph — retaking it will not help. Please tell your administrator."
            ),
        ) from exc
    except ScanRejected as exc:
        # 422: the request was well-formed but the image cannot be analysed.
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=exc.reason
        ) from exc
    except ObjectStoreError as exc:
        # Analysis succeeded but the encrypted image could not be stored. Reported as
        # unavailable rather than invalid: nothing about the photo is wrong.
        logger.error("Image storage failed while saving a scan: %s", exc)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=(
                "The analysis ran but the image could not be saved, so the scan was "
                "not recorded. Image storage may be unavailable."
            ),
        ) from exc

    return presenter.scan_to_schema(scan)


@router.get("/patients/{patient_id}/scans", response_model=list[ScanListItem])
async def list_patient_scans(
    patient: LoadedPatient,
    staff: CurrentStaff,
    session: Annotated[AsyncSession, Depends(get_session)],
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
) -> list[ScanListItem]:
    result = await session.execute(
        select(Scan)
        .where(Scan.patient_id == patient.id, Scan.status == ScanStatus.complete)
        .order_by(Scan.captured_at.desc())
        .limit(limit)
    )
    return [ScanListItem.model_validate(scan) for scan in result.scalars().all()]


@router.get("/scans/{scan_id}", response_model=ScanOut)
async def get_scan(
    scan: LoadedScan,
    request: Request,
    staff: CurrentStaff,
    session: Annotated[AsyncSession, Depends(get_session)],
) -> ScanOut:
    await audit.record(
        session,
        action=AuditAction.scan_view,
        actor_staff_id=staff.id,
        entity_type="scan",
        entity_id=scan.id,
        patient_id=scan.patient_id,
        request=request,
    )
    return presenter.scan_to_schema(scan)


@router.get("/scans/{scan_id}/image")
async def get_scan_image(
    scan: LoadedScan,
    request: Request,
    staff: CurrentStaff,
    session: Annotated[AsyncSession, Depends(get_session)],
) -> Response:
    """Decrypt and return the stored photograph.

    Every retrieval is audited: this is the endpoint that answers "who looked at
    this patient's photo".
    """
    payload = await _fetch_encrypted(
        storage_key=scan.storage_key,
        wrapped_key=scan.wrapped_key,
        nonce=scan.nonce,
        retained=scan.image_retained,
    )

    await audit.record(
        session,
        action=AuditAction.image_view,
        actor_staff_id=staff.id,
        entity_type="scan",
        entity_id=scan.id,
        patient_id=scan.patient_id,
        request=request,
    )
    return Response(
        content=payload,
        media_type=scan.content_type or "image/jpeg",
        headers={
            # Patient imagery must never be cached by intermediaries.
            "Cache-Control": "no-store, private",
        },
    )


@router.get("/scans/{scan_id}/overlays/{metric}")
async def get_scan_overlay(
    metric: MetricKey,
    scan: LoadedScan,
    request: Request,
    staff: CurrentStaff,
    session: Annotated[AsyncSession, Depends(get_session)],
) -> Response:
    """Decrypt and return one metric's heatmap overlay."""
    result = await session.execute(
        select(Overlay).where(Overlay.scan_id == scan.id, Overlay.metric == metric)
    )
    overlay = result.scalar_one_or_none()
    if overlay is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="No overlay was stored for this measurement.",
        )

    payload = await _fetch_encrypted(
        storage_key=overlay.storage_key,
        wrapped_key=overlay.wrapped_key,
        nonce=overlay.nonce,
        retained=True,
    )

    await audit.record(
        session,
        action=AuditAction.image_view,
        actor_staff_id=staff.id,
        entity_type="overlay",
        entity_id=overlay.id,
        patient_id=scan.patient_id,
        request=request,
        detail={"metric": str(metric)},
    )
    return Response(
        content=payload,
        media_type=overlay.content_type or "image/png",
        headers={"Cache-Control": "no-store, private"},
    )


# ──────────────────────────────── helpers ──────────────────────────────────


async def _read_capped(photo: UploadFile) -> bytes:
    """Read the upload, refusing anything over the configured limit."""
    settings = get_settings()
    limit = settings.max_upload_bytes

    chunks: list[bytes] = []
    total = 0
    while chunk := await photo.read(_CHUNK_SIZE):
        total += len(chunk)
        if total > limit:
            raise HTTPException(
                status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
                detail=f"Image is larger than the {limit / (1024 * 1024):.0f} MB limit.",
            )
        chunks.append(chunk)

    if total == 0:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="No image was uploaded."
        )
    return b"".join(chunks)


async def _fetch_encrypted(
    *,
    storage_key: str | None,
    wrapped_key: bytes | None,
    nonce: bytes | None,
    retained: bool,
) -> bytes:
    """Load and decrypt one stored object, mapping failures onto HTTP codes."""
    if not retained or not storage_key or not wrapped_key or not nonce:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=(
                "No image is stored for this scan. It may not have been kept, or its "
                "retention period may have passed."
            ),
        )

    store = get_object_store()
    try:
        ciphertext = await store.get(storage_key)
    except ObjectNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Stored image is no longer present."
        ) from exc
    except ObjectStoreError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Image storage is unavailable.",
        ) from exc

    try:
        return unseal(ciphertext, wrapped_key, nonce, aad=storage_key)
    except DecryptionError as exc:
        # Integrity failure — surfaced rather than served as possibly-wrong data.
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Stored image failed its integrity check and was not returned.",
        ) from exc
