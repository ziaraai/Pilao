"""« Qui a gagné avant » (US-2.6): what the page shows. The amounts are the ones public buyers
published: they are not the company's, and stay visible without « Voit les prix »."""

from datetime import date
from typing import Literal

from pydantic import BaseModel, Field


class WinnerOut(BaseModel):
    name: str | None
    siret: str | None


class PastAwardOut(BaseModel):
    source: Literal["decp", "boamp"]
    title: str
    lot: str | None
    signed_on: date | None
    # notice: only the day the award was published is known
    dated_by: Literal["contract", "notice"] = "contract"
    ends_on: date | None
    months: int | None
    published_amount_cents: int | None
    published_yearly_cents: int | None  # over the length, for more than a year
    ceiling: bool  # a framework agreement: the most that may be ordered
    offers: int | None
    winners: list[WinnerOut]
    url: str | None
    note: str | None


class PastAwardsOut(BaseModel):
    # no_buyer: the dossier does not say who buys
    status: Literal["searching", "ready", "error", "no_buyer"]
    buyer_name: str | None = None
    buyer_known: bool = False  # recognised by its number: its signed contracts were read
    before: list[PastAwardOut] = Field(default_factory=list)
    others: list[PastAwardOut] = Field(default_factory=list)
    missing: list[Literal["decp", "boamp"]] = Field(default_factory=list)
