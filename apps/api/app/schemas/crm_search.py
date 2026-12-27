"""The search of the CRM (ADR-066): the words and dates of the lists, then one search for all."""

import uuid
from datetime import date
from typing import Annotated, Literal

from fastapi import Query
from pydantic import BaseModel

# the query of the lists: ``?q=vitres dupont&from=2026-12-01&to=2026-12-31`` (days included)
Search = Annotated[str | None, Query(max_length=200)]
From = Annotated[date | None, Query(alias="from")]
To = Annotated[date | None, Query(alias="to")]

SearchKind = Literal[
    "client",
    "contract",
    "project",
    "quote",
    "invoice",
    "order",
    "bid",
    "agent",
    "product",
    "supplier",
]


class SearchItemOut(BaseModel):
    """A record found: never an amount in it."""

    kind: SearchKind
    id: uuid.UUID
    title: str
    detail: str
    href: str  # its screen


class SearchOut(BaseModel):
    items: list[SearchItemOut]
    more: list[SearchKind]  # the kinds with other records than those listed
