from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, EmailStr, Field


class RegisterIn(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=256)
    display_name: str | None = Field(default=None, max_length=120)


class LoginIn(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=256)


class EmailIn(BaseModel):
    email: EmailStr


class TokenIn(BaseModel):
    token: str = Field(min_length=20, max_length=200)


class ResetIn(TokenIn):
    password: str = Field(min_length=1, max_length=256)


class PasswordIn(BaseModel):
    password: str = Field(min_length=1, max_length=256)


class ChangePasswordIn(BaseModel):
    current_password: str = Field(min_length=1, max_length=256)
    new_password: str = Field(min_length=1, max_length=256)


class ProfilePatchIn(BaseModel):
    display_name: str | None = Field(default=None, max_length=120)


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    email: str
    display_name: str | None
    role: str
    email_verified: bool
    # False for Google-only accounts: they confirm sensitive actions with Google instead.
    has_password: bool = True
    created_at: datetime


class SessionStateOut(BaseModel):
    """Login/verify/reset result. The CSRF token is returned so the SPA can keep it in memory."""

    user: UserOut
    csrf_token: str


class CsrfOut(BaseModel):
    csrf_token: str
    authenticated: bool


class MessageOut(BaseModel):
    message: str


class SessionOut(BaseModel):
    id: uuid.UUID
    device: str
    created_at: datetime
    last_seen_at: datetime
    current: bool
