"""Generated report: narrative prose plus structured suggestions."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import DateTime, ForeignKey, String, Text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db import Base, TimestampMixin, UUIDPrimaryKeyMixin


class Report(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    __tablename__ = "reports"

    scan_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("scans.id", ondelete="CASCADE"), unique=True, index=True, nullable=False
    )

    # 'template' or 'claude' — recorded so a report's provenance is always visible.
    narrative_provider: Mapped[str] = mapped_column(String(32), nullable=False)
    narrative_model: Mapped[str | None] = mapped_column(String(64))
    narrative_text: Mapped[str] = mapped_column(Text, nullable=False)

    # Structured suggestions from `recommendations.rules` — ingredient and routine
    # guidance derived from the scores, never from free-form model invention.
    suggestions: Mapped[list[dict[str, Any]]] = mapped_column(
        JSONB, default=list, nullable=False
    )

    # Copy version shown to this patient, for historical fidelity.
    claims_version: Mapped[str] = mapped_column(String(16), nullable=False)
    generated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)

    scan: Mapped["Scan"] = relationship(back_populates="report")  # noqa: F821
