"""What the company answered for one dossier (« À remplir », ADR-100): read by the table, by the
drafting and by the guards of the memoir."""

import re
from collections.abc import Iterable

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import Bid, BidAnswer
from app.domain.essentials import USUAL_COMMITMENTS
from app.domain.memoir_checks import marker_key
from app.domain.promises import Promise, measures
from app.domain.to_fill import promise_in

COMMITMENT, PROMISE = "commitment:", "promise:"
FLAGGED = 300  # characters of a sentence kept in the flag of a chapter


def answers_of(db: Session, bid: Bid) -> dict[str, BidAnswer]:
    rows = select(BidAnswer).where(BidAnswer.bid_id == bid.id).order_by(BidAnswer.created_at)
    return {row.key: row for row in db.scalars(rows)}


def promise_key(sentence: str) -> str:
    """The same promise has one key: its subject and its figure, else its own words."""
    found = promise_in(sentence)
    if found is None:
        return PROMISE + marker_key(sentence)[:FLAGGED]
    figures = "".join(f"{number}{unit}" for number, unit in sorted(measures(found[1])))
    return f"{PROMISE}{found[0]}:{figures}"


def promises_in(answers: Iterable[BidAnswer]) -> list[Promise]:
    """What was accepted for this dossier: the memoir is not to be validated again for it."""
    held: list[Promise] = []
    for row in answers:
        if row.key.startswith(COMMITMENT):
            usual = USUAL_COMMITMENTS[row.key.removeprefix(COMMITMENT)]
            held.append(Promise(row.value, usual.about))
        elif row.key.startswith(PROMISE):
            found, said = promise_in(row.value), row.value[:FLAGGED]
            held.append(
                Promise(found[1], USUAL_COMMITMENTS[found[0]].about)
                if found
                else Promise(said, re.escape(marker_key(said)))
            )
    return held


def promises_of(db: Session, bid: Bid) -> list[Promise]:
    return promises_in(answers_of(db, bid).values())
