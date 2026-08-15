"""Append-only audit log.

Every read or write touching patient data writes a row here. This is a compliance
requirement under the privacy regimes that cover facial images, and it is the only
way to answer "who looked at this patient's photos, and when".

Rows are never updated or deleted by application code. When a patient exercises
deletion, their images and records go but the audit entries remain, with the
patient reference retained so the deletion itself stays provable.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from enum import StrEnum
from typing import Any

from sqlalchemy import Boolean, DateTime, Enum, ForeignKey, String
from sqlalchemy.dialects.postgresql import INET, JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base, UUIDPrimaryKeyMixin


class AuditAction(StrEnum):
    login_success = "login_success"
    login_failure = "login_failure"
    logout = "logout"
    token_refresh = "token_refresh"

    patient_create = "patient_create"
    patient_view = "patient_view"
    patient_update = "patient_update"
    patient_delete = "patient_delete"
    patient_export = "patient_export"

    consent_grant = "consent_grant"
    consent_withdraw = "consent_withdraw"

    scan_create = "scan_create"
    scan_view = "scan_view"
    scan_rejected = "scan_rejected"
    image_view = "image_view"

    report_view = "report_view"
    report_export = "report_export"

    retention_purge = "retention_purge"
    staff_create = "staff_create"


class AuditLog(Base, UUIDPrimaryKeyMixin):
    __tablename__ = "audit_logs"

    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True, nullable=False)

    # Null for system-initiated actions such as the retention purge.
    actor_staff_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("staff.id", ondelete="SET NULL"), index=True
    )
    action: Mapped[AuditAction] = mapped_column(
        Enum(AuditAction, name="audit_action", native_enum=True), index=True, nullable=False
    )
    succeeded: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)

    entity_type: Mapped[str | None] = mapped_column(String(32))
    # Intentionally not a foreign key: audit rows outlive the records they describe.
    entity_id: Mapped[uuid.UUID | None] = mapped_column(index=True)
    # Retained through patient deletion so the deletion remains provable.
    patient_id: Mapped[uuid.UUID | None] = mapped_column(index=True)

    ip_address: Mapped[str | None] = mapped_column(INET)
    user_agent: Mapped[str | None] = mapped_column(String(400))

    # Never holds image bytes, credentials, or narrative text.
    detail: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict, nullable=False)

    def __repr__(self) -> str:  # pragma: no cover - debugging aid
        return f"<AuditLog {self.action} entity={self.entity_type}:{self.entity_id}>"
