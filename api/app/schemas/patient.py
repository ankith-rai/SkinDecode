"""Patient schemas."""

from __future__ import annotations

import uuid
from datetime import date, datetime

from pydantic import BaseModel, ConfigDict, Field


class PatientCreate(BaseModel):
    display_name: str = Field(min_length=1, max_length=200)
    clinic_reference: str | None = Field(default=None, max_length=64)
    date_of_birth: date | None = None
    # Fitzpatrick I-VI. Optional: the pipeline estimates it from the photo when absent.
    fitzpatrick_type: int | None = Field(default=None, ge=1, le=6)


class PatientUpdate(BaseModel):
    display_name: str | None = Field(default=None, min_length=1, max_length=200)
    clinic_reference: str | None = Field(default=None, max_length=64)
    date_of_birth: date | None = None
    fitzpatrick_type: int | None = Field(default=None, ge=1, le=6)


class PatientOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    display_name: str
    clinic_reference: str | None
    date_of_birth: date | None
    fitzpatrick_type: int | None
    created_at: datetime


class PatientListItem(PatientOut):
    """List row, with the fields the clinic list view needs."""

    scan_count: int = 0
    last_scan_at: datetime | None = None
    has_active_consent: bool = False
