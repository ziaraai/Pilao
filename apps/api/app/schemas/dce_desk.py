"""The Windows program « Pilao DCE » (ADR-105): its key, and what it is given."""

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel

from app.domain.dce_library import Rank, Trade
from app.domain.dce_sources import Platform


class DeskKeyOut(BaseModel):
    created_at: datetime | None  # None: no key
    used_at: datetime | None


class DeskNewKeyOut(BaseModel):
    key: str  # shown once


class DeskTradeOut(BaseModel):
    trade: Trade
    label: str


class DeskNoticeOut(BaseModel):
    """A notice whose DCE is to be taken by hand. Never which company waits for it."""

    id: uuid.UUID
    title: str
    buyer_name: str | None
    reference: str | None
    deadline_at: datetime | None
    platform: Platform
    site: str
    home_only: bool  # the link only gives the site's home page
    page_url: str | None
    notice_url: str | None
    guide: list[str]
    rank: Rank


class DeskListOut(BaseModel):
    trade: Trade
    trades: list[DeskTradeOut]
    notices: list[DeskNoticeOut]  # in the order to work them


class DeskRefusalOut(BaseModel):
    id: uuid.UUID
    name: str
    reason: str


class DeskDceOut(BaseModel):
    """Where one notice stands: what the program asks before « DCE complet »."""

    status: Literal["none", "draft", "done"]
    checking: int  # files sent, not checked yet
    files: list[str]
    refused: list[DeskRefusalOut]
