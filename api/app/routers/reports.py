"""Reports and progress tracking."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.analysis.regions import OVERALL_REGION
from app.db import get_session
from app.models import AuditAction, Report, Scan, ScanMetric, ScanStatus
from app.routers.common import LoadedPatient, LoadedScan
from app.schemas.report import ProgressOut, ReportOut
from app.security.deps import CurrentStaff
from app.services import audit, presenter

router = APIRouter(tags=["reports"])


@router.get("/scans/{scan_id}/report", response_model=ReportOut)
async def get_report(
    scan: LoadedScan,
    request: Request,
    staff: CurrentStaff,
    session: Annotated[AsyncSession, Depends(get_session)],
) -> ReportOut:
    result = await session.execute(select(Report).where(Report.scan_id == scan.id))
    report = result.scalar_one_or_none()
    if report is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="No report exists for this scan.",
        )

    await audit.record(
        session,
        action=AuditAction.report_view,
        actor_staff_id=staff.id,
        entity_type="report",
        entity_id=report.id,
        patient_id=scan.patient_id,
        request=request,
    )
    return presenter.report_to_schema(scan, report)


@router.get("/patients/{patient_id}/progress", response_model=ProgressOut)
async def get_progress(
    patient: LoadedPatient,
    staff: CurrentStaff,
    session: Annotated[AsyncSession, Depends(get_session)],
) -> ProgressOut:
    """Score trends over time, built from the aggregate row of each scan.

    Only whole-face aggregates are plotted: per-region series would multiply the
    lines sevenfold without telling the clinic anything the aggregate does not.
    """
    result = await session.execute(
        select(ScanMetric, Scan)
        .join(Scan, Scan.id == ScanMetric.scan_id)
        .where(
            Scan.patient_id == patient.id,
            Scan.status == ScanStatus.complete,
            ScanMetric.region == OVERALL_REGION,
        )
        .order_by(Scan.captured_at.asc())
    )
    rows = [(metric, scan) for metric, scan in result.all()]
    return presenter.progress_to_schema(patient.id, rows)
