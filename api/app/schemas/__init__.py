"""Pydantic request/response contracts."""

from app.schemas.auth import LoginRequest, LoginResponse, StaffCreate, StaffOut
from app.schemas.consent import (
    ConsentFormOut,
    ConsentGrantRequest,
    ConsentOut,
    ConsentSectionOut,
)
from app.schemas.patient import PatientCreate, PatientListItem, PatientOut, PatientUpdate
from app.schemas.report import (
    DisclaimersOut,
    ProgressOut,
    ReportOut,
    SuggestionOut,
    TrendPointOut,
    TrendSeriesOut,
)
from app.schemas.scan import (
    AppearanceRangeOut,
    ConfidenceBandOut,
    MetricScoreOut,
    QualityOut,
    RegionScoreOut,
    ScanListItem,
    ScanOut,
)

__all__ = [
    "AppearanceRangeOut",
    "ConfidenceBandOut",
    "ConsentFormOut",
    "ConsentGrantRequest",
    "ConsentOut",
    "ConsentSectionOut",
    "DisclaimersOut",
    "LoginRequest",
    "LoginResponse",
    "MetricScoreOut",
    "PatientCreate",
    "PatientListItem",
    "PatientOut",
    "PatientUpdate",
    "ProgressOut",
    "QualityOut",
    "RegionScoreOut",
    "ReportOut",
    "ScanListItem",
    "ScanOut",
    "StaffCreate",
    "StaffOut",
    "SuggestionOut",
    "TrendPointOut",
    "TrendSeriesOut",
]
