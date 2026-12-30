"""Which lots of its market a dossier answers (ADR-107): chosen above the opinion, or said in a
comment on the whole analysis; kept in ``bids.lot_label``."""

from dataclasses import dataclass
from typing import Any

from sqlalchemy.orm import Session

from app.db.models import AnalysisComment, Bid
from app.domain import analysis_points as points
from app.domain.lots import ALL, Lot, chosen, lots_of, only_for_others, said_in, written
from app.services.company_word import comments_of

READ_FOR = "read_for_lots"  # in the analysis: the choice its reading was given


@dataclass(frozen=True)
class Choice:
    lots: list[Lot]
    own: list[Lot] | None  # None: the company has not said; []: said, none of these
    read_for: str | None  # what the company had chosen when the DCE was read
    label: str | None  # what it has chosen now

    @property
    def asked(self) -> bool:
        """No opinion can be given: Pilao does not know what the company answers."""
        return len(self.lots) > 1 and not self.own

    @property
    def part(self) -> list[Lot]:
        """The company's lots when they are only some of the market; [] otherwise."""
        own = self.own or []
        return own if len(own) < len(self.lots) else []

    @property
    def read_again(self) -> bool:
        """The DCE was read for other lots than the ones answered now."""
        return not self.asked and (self.read_for or ALL) != (self.label or ALL)

    def speaks_of_others(self, text: str) -> bool:
        return only_for_others(self.lots, self.part, text)


def choice_of(db: Session, bid: Bid, data: dict[str, Any] | None) -> Choice:
    lots = lots_of(data)
    own = chosen(lots, bid.lot_label)
    if own is None and len(lots) > 1:  # commented before the choice existed: the last word
        for comment in reversed(comments_of(db, bid.id)):
            if comment.point == points.ALL and (own := said_in(lots, comment.text)):
                break
    return Choice(lots, own, (data or {}).get(READ_FOR), bid.lot_label)


def follow_comment(bid: Bid, comment: AnalysisComment, data: dict[str, Any] | None) -> None:
    """« Nous répondons seulement au lot 15 »: the dossier says it too."""
    lots = lots_of(data)
    if len(lots) > 1 and comment.point == points.ALL and (own := said_in(lots, comment.text)):
        bid.lot_label = written(own, lots)
