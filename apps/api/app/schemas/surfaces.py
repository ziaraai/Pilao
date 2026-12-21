"""Estimated hours (ADR-062): the company's cadences and the surfaces of a dossier."""

from decimal import Decimal
from typing import Annotated

from pydantic import BaseModel, Field, StringConstraints

from app.domain.surface_hours import clean

Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)]


class CadenceIn(BaseModel):
    name: Name
    m2_per_hour: Decimal = Field(ge=Decimal("0.1"), le=100_000, decimal_places=2)

    def cleaned(self) -> str:
        return clean(self.name, 80)


class CadencesIn(BaseModel):
    cadences: list[CadenceIn] = Field(max_length=60)


class CadenceOut(BaseModel):
    name: str
    m2_per_hour: str  # « 80.5 »
