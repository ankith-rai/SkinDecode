"""Scan and analysis-result schemas.

Every response that carries a score also carries its confidence, the disclaimer,
and the limitations. That is enforced by the schema rather than by convention: there
is no shape in which the API can return a number without its caveats.
"""

from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field

from app.compliance.claims import MetricKey
from app.models import ScanStatus


class ConfidenceBandOut(BaseModel):
    key: str
    label: str
    guidance: str


class RegionScoreOut(BaseModel):
    region: str
    label: str
    score: float
    confidence: float
    # The underlying physical measurement, kept so scores stay auditable.
    raw_value: float | None = None


class MetricScoreOut(BaseModel):
    metric: MetricKey
    label: str
    what_it_measures: str
    how_to_read: str
    unit: str
    score: float
    confidence: float
    confidence_band: ConfidenceBandOut
    regions: list[RegionScoreOut] = Field(default_factory=list)
    overlay_available: bool = False


class AppearanceRangeOut(BaseModel):
    low: int
    high: int
    confidence: float
    # Always populated from the claims file — the estimate is never shown bare.
    note: str


class QualityOut(BaseModel):
    signals: dict[str, float]
    hints: list[str] = Field(default_factory=list)
    hint_messages: list[str] = Field(default_factory=list)


class ScanOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    patient_id: uuid.UUID
    status: ScanStatus
    captured_at: datetime

    image_retained: bool
    retention_expires_at: datetime | None

    overall_confidence: float
    confidence_band: ConfidenceBandOut
    quality: QualityOut

    metrics: list[MetricScoreOut] = Field(default_factory=list)
    appearance_range: AppearanceRangeOut | None = None

    # Provenance, so a historical scan stays interpretable.
    landmark_backend: str | None = None
    pipeline_version: str | None = None
    claims_version: str | None = None

    # Mandatory context.
    disclaimer: str
    limitations: list[str]


class ScanListItem(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    captured_at: datetime
    status: ScanStatus
    overall_confidence: float | None
    image_retained: bool
