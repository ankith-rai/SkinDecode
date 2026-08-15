"""Scans, their per-region metric values, and the generated heatmap overlays.

Encryption model
----------------
Every stored image — the original photo and each heatmap overlay — gets its own
AES-256-GCM data key. That key is wrapped by the configured master key and stored
alongside the object reference in `wrapped_key`, with its `nonce`. Object storage
therefore only ever holds ciphertext, and compromising the bucket alone yields
nothing readable.

When a patient declines `photo_storage`, analysis still runs but the original is
never written: `storage_key` stays null and `image_retained` is false.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from enum import StrEnum
from typing import Any

from sqlalchemy import (
    Boolean,
    DateTime,
    Enum,
    Float,
    ForeignKey,
    Integer,
    LargeBinary,
    String,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.compliance.claims import MetricKey
from app.db import Base, TimestampMixin, UUIDPrimaryKeyMixin

# Defined once and reused by both `ScanMetric` and `Overlay`: sharing the same
# Enum instance stops SQLAlchemy from emitting CREATE TYPE twice for one pg type.
METRIC_KEY_ENUM = Enum(MetricKey, name="metric_key", native_enum=True)


class ScanStatus(StrEnum):
    pending = "pending"      # row created, image not yet accepted
    analyzing = "analyzing"  # pipeline running
    complete = "complete"
    failed = "failed"        # pipeline error
    rejected = "rejected"    # image failed validation or the face gate


class EncryptedObjectMixin:
    """Columns describing one encrypted object in storage."""

    storage_key: Mapped[str | None] = mapped_column(String(512))
    wrapped_key: Mapped[bytes | None] = mapped_column(LargeBinary)
    nonce: Mapped[bytes | None] = mapped_column(LargeBinary)
    sha256: Mapped[str | None] = mapped_column(String(64))
    size_bytes: Mapped[int | None] = mapped_column(Integer)
    content_type: Mapped[str | None] = mapped_column(String(64))


class Scan(Base, UUIDPrimaryKeyMixin, TimestampMixin, EncryptedObjectMixin):
    __tablename__ = "scans"

    patient_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("patients.id", ondelete="CASCADE"), index=True, nullable=False
    )
    # Staff member who performed the capture — the accountable actor.
    staff_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("staff.id", ondelete="SET NULL")
    )
    # Consent record in force at capture time.
    consent_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("consents.id", ondelete="SET NULL")
    )

    status: Mapped[ScanStatus] = mapped_column(
        Enum(ScanStatus, name="scan_status", native_enum=True),
        default=ScanStatus.pending,
        nullable=False,
    )
    rejection_reason: Mapped[str | None] = mapped_column(String(300))

    captured_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), index=True, nullable=False
    )
    # Null when the original was never stored (storage consent declined).
    retention_expires_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), index=True
    )
    image_retained: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)

    # Measured image-quality signals feeding confidence — see analysis/quality.py.
    quality: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict, nullable=False)
    overall_confidence: Mapped[float | None] = mapped_column(Float)

    # Which landmark backend ran; the coarse fallback carries a confidence penalty,
    # so recording it makes historical scores interpretable.
    landmark_backend: Mapped[str | None] = mapped_column(String(32))
    # Fitzpatrick type used for calibration, whether supplied or estimated.
    calibration_tone: Mapped[int | None] = mapped_column(Integer)
    pipeline_version: Mapped[str | None] = mapped_column(String(16))
    claims_version: Mapped[str | None] = mapped_column(String(16))

    patient: Mapped["Patient"] = relationship(back_populates="scans")  # noqa: F821
    metrics: Mapped[list[ScanMetric]] = relationship(
        back_populates="scan", cascade="all, delete-orphan", lazy="selectin"
    )
    overlays: Mapped[list[Overlay]] = relationship(
        back_populates="scan", cascade="all, delete-orphan", lazy="selectin"
    )
    report: Mapped["Report | None"] = relationship(  # noqa: F821
        back_populates="scan", cascade="all, delete-orphan", uselist=False
    )

    def __repr__(self) -> str:  # pragma: no cover - debugging aid
        return f"<Scan {self.id} status={self.status}>"


class ScanMetric(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    """One measurement: a metric, in a region, with its own confidence.

    `raw_value` keeps the underlying index (erythema index, ITA°, ridge density…)
    so scores can be recalibrated later without re-analysing stored images.
    `region` is 'overall' for the whole-face aggregate.
    """

    __tablename__ = "scan_metrics"
    __table_args__ = (
        UniqueConstraint("scan_id", "metric", "region", name="uq_scan_metrics_scan_metric_region"),
    )

    scan_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("scans.id", ondelete="CASCADE"), index=True, nullable=False
    )
    metric: Mapped[MetricKey] = mapped_column(METRIC_KEY_ENUM, nullable=False)
    region: Mapped[str] = mapped_column(String(32), nullable=False)

    # Null on the 'overall' aggregate row, which has no single physical measurement.
    raw_value: Mapped[float | None] = mapped_column(Float)
    normalized_score: Mapped[float] = mapped_column(Float, nullable=False)
    confidence: Mapped[float] = mapped_column(Float, nullable=False)

    # For skin_age, the reported band. Null for all other metrics.
    range_low: Mapped[float | None] = mapped_column(Float)
    range_high: Mapped[float | None] = mapped_column(Float)

    scan: Mapped[Scan] = relationship(back_populates="metrics")


class Overlay(Base, UUIDPrimaryKeyMixin, TimestampMixin, EncryptedObjectMixin):
    """An encrypted heatmap PNG highlighting where one metric scored strongest."""

    __tablename__ = "overlays"
    __table_args__ = (UniqueConstraint("scan_id", "metric", name="uq_overlays_scan_metric"),)

    scan_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("scans.id", ondelete="CASCADE"), index=True, nullable=False
    )
    metric: Mapped[MetricKey] = mapped_column(METRIC_KEY_ENUM, nullable=False)

    scan: Mapped[Scan] = relationship(back_populates="overlays")
