"""Putting back what was archived (ADR-102): a dossier, a client, an agent, an article, a
supplier. Nothing was lost: no « oui » is asked."""

import uuid
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, Literal

from pydantic import Field
from sqlalchemy import select

from app.db.models import Bid, CrmAgent, CrmClient, CrmProduct, CrmSupplier
from app.domain.assistant import said_words
from app.schemas.assistant import ToolOut
from app.schemas.crm_search import SearchKind
from app.services import bids, crm_clients, crm_suppliers, crm_team
from app.services.assistant.arguments import Arguments, Words
from app.services.assistant.asker import Asker
from app.services.assistant.crm_acts import done
from app.services.assistant.facts import said
from app.services.assistant.records import NAMES, choose

SHOWN = 20
Archived = Literal["bid", "client", "agent", "product", "supplier"]


class PutBack(Arguments):
    step: Literal["list", "restore"] = Field(
        description="list : dire ce qui est archivé ; restore : le remettre."
    )
    what: Words | None = Field(default=None, description="restore : son nom.")
    kind: Archived | None = Field(
        default=None,
        description="bid : un dossier ; client ; agent ; product : un article ; supplier.",
    )


@dataclass(frozen=True)
class _Aside:
    kind: SearchKind
    id: uuid.UUID
    name: str


_TABLES: dict[SearchKind, Any] = {
    "bid": Bid,
    "client": CrmClient,
    "agent": CrmAgent,
    "product": CrmProduct,
    "supplier": CrmSupplier,
}


def _bid(ask: Asker, bid_id: uuid.UUID) -> object:
    return bids.set_archived(ask.db, ask.user, ask.db.get_one(Bid, bid_id), False)


_BACK: dict[SearchKind, Callable[[Asker, uuid.UUID], object]] = {
    "bid": _bid,
    "client": lambda ask, i: crm_clients.restore_client(ask.db, ask.user, i),
    "agent": lambda ask, i: crm_team.restore_agent(ask.db, ask.user, i),
    "product": lambda ask, i: crm_team.restore_product(ask.db, ask.user, i),
    "supplier": lambda ask, i: crm_suppliers.restore_supplier(ask.db, ask.user, i),
}


def _aside(ask: Asker, only: Archived | None) -> list[_Aside]:
    """What this account may see among the archives, the last put aside first."""
    found: list[tuple[Any, _Aside]] = []
    for kind, table in _TABLES.items():
        if kind in ask.kinds and only in (None, kind):
            for row in ask.db.scalars(select(table).where(table.archived_at.is_not(None))):
                name = row.title if kind == "bid" else row.name
                found.append((row.archived_at, _Aside(kind, row.id, name)))
    return [a for _, a in sorted(found, key=lambda f: f[0], reverse=True)]


def put_back(ask: Asker, args: PutBack) -> ToolOut:
    found = _aside(ask, args.kind)
    if args.step == "list":
        shown = [{"type": NAMES[a.kind], "nom": a.name} for a in found[:SHOWN]]
        more = len(found) - len(shown) or None
        return ToolOut(
            ok=True,
            facts={"archives": shown or "rien n'est archivé", **said(non_montres=more)},
        )
    words = (said_words(args.what) or args.what) if args.what else None  # « le client Dupont »
    one = choose(found, words, lambda a: a.name, "Lequel remettre, parmi ce qui est archivé ?")
    if isinstance(one, ToolOut):
        return one
    _BACK[one.kind](ask, one.id)
    return done(ask, one.kind, one.id, "C'est remis parmi les autres.")
