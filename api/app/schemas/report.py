"""Report and progress-tracking schemas."""

from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import BaseModel, Field

from app.compliance.claims import MetricKey
from app.schemas.scan import ScanOut


class SuggestionOut(BaseModel):
    key: str
    title: str
    detail: str
    slot: str
    related_metrics: list[str] = Field(default_factory=list)
    caution: str | None = None


class DisclaimersOut(BaseModel):
    primary: str
    badge: str
    report_footer: str


class ReportOut(BaseModel):
    scan: ScanOut

    narrative: str
    narrative_provider: str
    narrative_model: str | None = None

    suggestions: list[SuggestionOut] = Field(default_factory=list)
    # Attributes measured too unreliably to base advice on, named so their absence
    # from the suggestions is explained rather than silent.
    skipped_low_confidence: list[str] = Field(default_factory=list)

    disclaimers: DisclaimersOut
    limitations: list[str]
    claims_version: str
    generated_at: datetime


class TrendPointOut(BaseModel):
    scan_id: uuid.UUID
    captured_at: datetime
    score: float
    confidence: float


class TrendSeriesOut(BaseModel):
    metric: MetricKey
    label: str
    points: list[TrendPointOut] = Field(default_factory=list)


class ProgressOut(BaseModel):
    patient_id: uuid.UUID
    series: list[TrendSeriesOut] = Field(default_factory=list)
    # Comparability caveat, from the claims file.
    comparability_note: str
    limitations: list[str]
