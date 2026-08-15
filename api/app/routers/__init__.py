"""HTTP routers."""

from app.routers import auth, consent, patients, privacy, reports, scans

__all__ = ["auth", "consent", "patients", "privacy", "reports", "scans"]
