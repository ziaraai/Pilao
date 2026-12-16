"""The CRM module, lot 2 (ADR-059): the team, the products, the rhythm, the projects, the visits
and the agent's page."""

import uuid
from datetime import datetime
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator

from app.schemas.crm import _blank_to_none

AgentName = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]
Small = Annotated[str, StringConstraints(strip_whitespace=True, max_length=120)]
Unit = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=30)]


# ---------- team ---------------------------------------------------------------------------


class AgentIn(BaseModel):
    name: AgentName
    phone: Annotated[str, StringConstraints(strip_whitespace=True, max_length=40)] | None = None
    qualification: Small | None = None
    hourly_cost_cents: Annotated[int, Field(ge=1, le=100_000)] | None = None

    @field_validator("phone", "qualification", mode="before")
    @classmethod
    def _empty(cls, value: object) -> object:
        return _blank_to_none(value)


class AgentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    phone: str | None
    qualification: str | None
    hourly_cost_cents: int | None
    archived: bool
    has_link: bool
    link_created_at: datetime | None


class AgentLinkOut(BaseModel):
    """The agent's personal address: shown once, only its hash is kept."""

    url: str


class ProductIn(BaseModel):
    name: AgentName
    unit: Unit
    cost_cents: Annotated[int, Field(ge=0, le=100_000_000)] = 0


class ProductOut(BaseModel):
    id: uuid.UUID
    name: str
    unit: str
    cost_cents: int
    archived: bool
