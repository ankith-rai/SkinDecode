"""Shared router dependencies."""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import Depends, HTTPException, Path, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import get_session
from app.models import Patient, Scan
from app.schemas.scan import ScanOut  # noqa: F401 - re-exported for router typing


async def load_patient(
    patient_id: Annotated[uuid.UUID, Path()],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> Patient:
    """Fetch a patient or 404.

    The message deliberately does not distinguish "no such patient" from "not
    yours", so the endpoint cannot be used to probe which ids exist.
    """
    patient = await session.get(Patient, patient_id)
    if patient is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Patient not found."
        )
    return patient


async def load_scan(
    scan_id: Annotated[uuid.UUID, Path()],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> Scan:
    scan = await session.get(Scan, scan_id)
    if scan is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Scan not found.")
    return scan


LoadedPatient = Annotated[Patient, Depends(load_patient)]
LoadedScan = Annotated[Scan, Depends(load_scan)]
