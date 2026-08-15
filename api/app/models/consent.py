"""Consent records.

Consent is versioned, scoped, and withdrawable. A scan may only proceed while an
active consent covering `analysis` exists; storing the photo additionally requires
`photo_storage`. Withdrawal is recorded rather than deleted, because the clinic
needs to be able to show *when* permission changed.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import DateTime, ForeignKey, Integer, String
from sqlalchemy.dialects.postgresql import ARRAY, JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.compliance.claims import ConsentScope
from app.db import Base, TimestampMixin, UUIDPrimaryKeyMixin


class Consent(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    __tablename__ = "consents"

    patient_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("patients.id", ondelete="CASCADE"), index=True, nullable=False
    )

    # Version of the consent copy the patient actually saw.
    version: Mapped[str] = mapped_column(String(16), nullable=False)
    scopes: Mapped[list[str]] = mapped_column(ARRAY(String(32)), nullable=False)

    granted_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    granted_by_staff_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("staff.id", ondelete="SET NULL")
    )

    withdrawn_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    withdrawn_by_staff_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("staff.id", ondelete="SET NULL")
    )

    # Retention window the patient agreed to, in days.
    retention_days: Mapped[int] = mapped_column(Integer, nullable=False)

    # Optional on-screen signature, stored encrypted in object storage.
    signature_key: Mapped[str | None] = mapped_column(String(512))

    # Non-identifying evidence of the consent event: device, app version, locale.
    # Deliberately excludes anything that would add a new identifier.
    evidence: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict, nullable=False)

    patient: Mapped["Patient"] = relationship(back_populates="consents")  # noqa: F821

    @property
    def is_active(self) -> bool:
        return self.withdrawn_at is None

    def allows(self, scope: ConsentScope) -> bool:
        """True when this consent is active and covers `scope`."""
        return self.is_active and scope.value in self.scopes

    def withdraw(self, *, staff_id: uuid.UUID | None) -> None:
        if self.withdrawn_at is not None:
            return
        self.withdrawn_at = datetime.now(UTC)
        self.withdrawn_by_staff_id = staff_id
