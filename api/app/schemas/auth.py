"""Authentication and staff schemas."""

from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, EmailStr, Field

from app.models import StaffRole
from app.security.passwords import MIN_PASSWORD_LENGTH


class LoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=256)


class StaffOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    email: EmailStr
    full_name: str
    role: StaffRole
    is_active: bool
    last_login_at: datetime | None = None


class LoginResponse(BaseModel):
    """Returned on successful login.

    Tokens are also set as httpOnly cookies; they are echoed here so scripted and
    test clients can authenticate without a cookie jar.
    """

    staff: StaffOut
    access_token: str
    access_token_expires_at: datetime


class StaffCreate(BaseModel):
    email: EmailStr
    full_name: str = Field(min_length=1, max_length=200)
    password: str = Field(min_length=MIN_PASSWORD_LENGTH, max_length=256)
    role: StaffRole = StaffRole.clinician
