"""Who asks, and what this account may see (the same rights as the screens: ADR-066)."""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Annotated, Literal

from fastapi import Depends
from sqlalchemy.orm import Session

from app.ai.embeddings import Embedder, get_embedder
from app.core.email import Mailer, get_mailer
from app.db.models import AssistantConversation, Organization, User
from app.domain.assistant import hours_said, number_said
from app.domain.live import OWN_TONGUE
from app.integrations.recherche_entreprises import CompanyDirectory, get_company_directory
from app.modules import has_module
from app.schemas.crm_search import SearchKind
from app.storage.objects import ObjectStorage, get_storage
from app.workers.queue import JobQueue, get_job_queue

# What comes next: the model is asked, a tool runs, the answer is kept
Next = Literal["think", "tool", "answer"]


def _go_on(_: Next) -> None:
    """In writing, nothing comes in between."""


# made of prices, a quote given as a file included
PRICED: frozenset[str] = frozenset({"quote", "invoice", "order", "import", "share", "supplier"})


@dataclass(frozen=True)
class Means:
    """What the screens act with, and the assistant too (ADR-077)."""

    queue: JobQueue
    mailer: Mailer
    storage: ObjectStorage
    directory: CompanyDirectory
    embedder: Embedder


def get_means(
    queue: Annotated[JobQueue, Depends(get_job_queue)],
    mailer: Annotated[Mailer, Depends(get_mailer)],
    storage: Annotated[ObjectStorage, Depends(get_storage)],
    directory: Annotated[CompanyDirectory, Depends(get_company_directory)],
    embedder: Annotated[Embedder, Depends(get_embedder)],
) -> Means:
    return Means(queue, mailer, storage, directory, embedder)


@dataclass(frozen=True)
class Asker:
    db: Session
    org: Organization
    user: User
    means: Means
    talk: AssistantConversation | None  # None: only what is offered is asked
    today: date  # in Paris
    page: str | None = None  # the screen the person is on: « ce dossier »
    about: str | None = None  # what they touched there, word for word: « raccourcis-le »
    said: tuple[str, ...] = ()  # in writing: the person's own words, to check a dictated price
    # told before each step; live, it raises when the person has gone on speaking
    before: Callable[[Next], None] = _go_on
    tongue: str = OWN_TONGUE  # the language of the answers: the operator's choice, aloud only

    @property
    def queue(self) -> JobQueue:
        return self.means.queue

    @property
    def crm(self) -> bool:
        return has_module(self.org, "crm")

    @property
    def bids(self) -> bool:
        return has_module(self.org, "reponse")

    @property
    def prices(self) -> bool:
        return self.user.can_see_prices

    def told(self, number: Decimal | None) -> Decimal | None:
        """A price or a share the person really wrote: one of the model's own is dropped, and
        asked again. Aloud, Pilao has no words to check: the draft flags the dictated price."""
        if number is None or not self.said or number_said(number, self.said):
            return number
        return None

    def told_hours(self, hours: Decimal | None) -> Decimal | None:
        """The same for a time: « 2 h 30 » is 2.5."""
        if self.told(hours) is None and hours is not None and not hours_said(hours, self.said):
            return None
        return hours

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
            if self.prices:
                out.append("supplier")
        return out
