"""Colleagues of an organization (US-1.5): invitations, roles."""

import uuid
from datetime import datetime
from typing import Literal, Self

from pydantic import BaseModel, EmailStr, Field, model_validator

Role = Literal["org_admin", "org_member"]


class MemberOut(BaseModel):
    id: uuid.UUID
    email: str
    full_name: str | None
    role: str
    sees_prices: bool  # an administrator always does
    status: Literal["active", "invited", "invitation_expired"]
    invited_at: datetime | None
    last_login_at: datetime | None
    is_me: bool


class InviteIn(BaseModel):
    email: EmailStr
    role: Role = "org_member"
    full_name: str | None = Field(default=None, max_length=200)
    sees_prices: bool = True


class RoleIn(BaseModel):
    role: Role


class MemberPatchIn(BaseModel):
    """What an administrator changes on a colleague: the role, the box « Voit les prix »."""

    role: Role | None = None
    sees_prices: bool | None = None

    @model_validator(mode="after")
    def _something(self) -> Self:
        if self.role is None and self.sees_prices is None:
            raise ValueError("Rien à modifier.")
        return self


class InvitationLookupIn(BaseModel):
    token: str = Field(min_length=1, max_length=200)


class InvitationOut(BaseModel):
    email: str
    full_name: str | None
    org_name: str
    role: str


class AcceptInvitationIn(BaseModel):
    token: str = Field(min_length=1, max_length=200)
    full_name: str = Field(min_length=1, max_length=200)
    password: str = Field(min_length=12, max_length=256)
    accept_terms: bool = False
