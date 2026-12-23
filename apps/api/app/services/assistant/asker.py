"""Who asks, and what this account may see (the same rights as the screens: ADR-066)."""

from dataclasses import dataclass
from datetime import date

from sqlalchemy.orm import Session

from app.db.models import AssistantConversation, Organization, User
from app.modules import has_module
from app.schemas.crm_search import SearchKind
from app.workers.queue import JobQueue

PRICED: frozenset[str] = frozenset({"quote", "invoice", "order"})  # made of prices


@dataclass(frozen=True)
class Asker:
    db: Session
    org: Organization
    user: User
    queue: JobQueue
    talk: AssistantConversation | None  # None: only what is offered is asked
    today: date  # in Paris

    @property
    def crm(self) -> bool:
        return has_module(self.org, "crm")

    @property
    def bids(self) -> bool:
        return has_module(self.org, "reponse")

    @property
    def prices(self) -> bool:
        return self.user.can_see_prices

    @property
    def kinds(self) -> list[SearchKind]:
        """The kinds of records this account may open, in the order people look for them."""
        out: list[SearchKind] = []
        if self.crm:
            out += ["client", "contract", "project"]
            if self.prices:
                out += ["quote", "invoice", "order"]
        if self.bids:
            out.append("bid")
        if self.crm:
            out += ["agent", "product"]
        return out
