"""Patient profiles.

Deliberately minimal: enough to identify a record inside the clinic and to
calibrate the analysis, and nothing more. Every additional personal field would
widen the breach surface for data that is already special-category.
"""

from __future__ import annotations

import uuid
from datetime import date

from sqlalchemy import Date, ForeignKey, Integer, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db import Base, TimestampMixin, UUIDPrimaryKeyMixin


class Patient(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    __tablename__ = "patients"
    __table_args__ = (
        UniqueConstraint("clinic_reference", name="uq_patients_clinic_reference"),
    )

    # The clinic's own chart/file number, if they use one.
    clinic_reference: Mapped[str | None] = mapped_column(String(64), index=True)
    display_name: Mapped[str] = mapped_column(String(200), nullable=False)
    date_of_birth: Mapped[date | None] = mapped_column(Date)

    # Fitzpatrick I-VI. Used by `analysis.calibration` to set tone-appropriate
    # baselines and to lower confidence where colour metrics are less reliable.
    # Optional: absent means the pipeline estimates it from the image instead.
    fitzpatrick_type: Mapped[int | None] = mapped_column(Integer)

    created_by_staff_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("staff.id", ondelete="SET NULL")
    )

    consents: Mapped[list["Consent"]] = relationship(  # noqa: F821
        back_populates="patient", cascade="all, delete-orphan", lazy="selectin"
    )
    scans: Mapped[list["Scan"]] = relationship(  # noqa: F821
        back_populates="patient", cascade="all, delete-orphan"
    )

    def __repr__(self) -> str:  # pragma: no cover - debugging aid
        return f"<Patient {self.id} ref={self.clinic_reference}>"
