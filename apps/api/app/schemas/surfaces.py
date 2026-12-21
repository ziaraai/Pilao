"""Estimated hours (ADR-062): the company's cadences and the surfaces of a dossier."""

from decimal import Decimal
from typing import Annotated, Literal

from pydantic import BaseModel, Field, StringConstraints

from app.domain.surface_hours import MAX_AREA, MAX_PASSES, MAX_ZONES, clean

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


class ZoneUpdateIn(BaseModel):
    """One zone of the table. Its source is the server's: whatever is sent, a zone read keeps
    its file and page, one added by hand has none."""

    id: str = Field(min_length=1, max_length=40)
    site: str = Field(default="", max_length=200)
    room: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
    kind: str = Field(default="", max_length=80)
    area: Decimal | None = Field(default=None, gt=0, le=MAX_AREA, decimal_places=2)
    frequency: str = Field(default="", max_length=200)
    passes: Decimal | None = Field(default=None, gt=0, le=MAX_PASSES, decimal_places=2)
    line: str | None = Field(default=None, max_length=1000)


class ZonesIn(BaseModel):
    zones: list[ZoneUpdateIn] = Field(max_length=MAX_ZONES)


class ZoneOut(BaseModel):
    id: str
    site: str
    room: str
    kind: str
    area: str | None
    frequency: str  # as written in the DCE
    passes: str | None  # a year
    line: str | None  # the reference of its price line
    file: str | None  # None: added by hand
    page: int | None


class LineRefOut(BaseModel):
    ref: str
    section: str
    label: str
    unit: str


class SurfacesOut(BaseModel):
    status: Literal["none", "reading", "ready", "error"]
    error: str | None
    warnings: list[str]
    outdated: bool  # the DCE has other documents since the reading
    zones: list[ZoneOut]
    lines: list[LineRefOut]  # the price lines a zone can be tied to
    area: str  # m² to do, a room with two works counted twice
    year_hours: str  # of the complete zones
    incomplete: int
    missing_cadences: list[str]
    to_fill: int  # the empty lines with a proposal


class EstimateOut(BaseModel):
    """The proposal of a price line: never written without a click."""

    hours: str | None
    basis: str  # « par jour »
    detail: list[str]
    missing: list[str]
