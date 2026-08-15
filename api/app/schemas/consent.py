"""Consent schemas."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from app.compliance.claims import ConsentScope


class ConsentSectionOut(BaseModel):
    """One grantable permission, as shown on screen."""

    scope: ConsentScope
    title: str
    body: str
    required: bool


class ConsentFormOut(BaseModel):
    """Everything the UI needs to render the consent step."""

    version: str
    sections: list[ConsentSectionOut]
    withdrawal_notice: str
    disclaimer: str
    capture_notice: str
    default_retention_days: int


class ConsentGrantRequest(BaseModel):
    scopes: list[ConsentScope] = Field(min_length=1)
    # Omitted means the configured default.
    retention_days: int | None = Field(default=None, ge=1, le=3650)
    # Non-identifying context: device label, app version, locale.
    evidence: dict[str, Any] = Field(default_factory=dict)


class ConsentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    patient_id: uuid.UUID
    version: str
    scopes: list[str]
    retention_days: int
    granted_at: datetime
    withdrawn_at: datetime | None
    is_active: bool
