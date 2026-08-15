"""SQLAlchemy models.

Importing every model here ensures they are all registered on `Base.metadata`
before mapper configuration and before Alembic autogenerate runs.
"""

from app.models.audit import AuditAction, AuditLog
from app.models.consent import Consent
from app.models.patient import Patient
from app.models.report import Report
from app.models.scan import Overlay, Scan, ScanMetric, ScanStatus
from app.models.staff import RefreshToken, Staff, StaffRole

__all__ = [
    "AuditAction",
    "AuditLog",
    "Consent",
    "Overlay",
    "Patient",
    "RefreshToken",
    "Report",
    "Scan",
    "ScanMetric",
    "ScanStatus",
    "Staff",
    "StaffRole",
]
