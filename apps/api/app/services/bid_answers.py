"""What the company answered for one dossier (« À remplir », ADR-100): read by the table, by the
drafting and by the guards of the memoir."""

import re
from collections.abc import Iterable
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import Bid, BidAnswer
from app.domain.essentials import USUAL_COMMITMENTS
from app.domain.memoir_checks import marker_key
from app.domain.promises import Promise, measures
from app.domain.to_fill import promise_in
from app.exports.dc_forms import is_turnover
from app.services.company_data import PERSON_ROLES

COMMITMENT, PROMISE, LINE = "commitment:", "promise:", "line:"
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


def point_key(flag: dict[str, Any]) -> str | None:
    """The line of « À remplir » a flag of the memoir is answered with (ADR-106); None: it is
    answered in its chapter, or it asks nothing (a promise without a figure)."""
    if flag.get("type") == "to_complete":
        return marker_key(str(flag.get("text") or ""))
    sentence = str(flag.get("term") or "")
    if flag.get("type") == "commitment" and measures(sentence):
        return promise_key(sentence)
    return None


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


def told_first(data: dict[str, Any], answers: Iterable[BidAnswer]) -> dict[str, Any]:
    """The company's data for one market: an answer of the dossier takes the place of what the
    profile says of the same thing, so the drafting never has two answers. The turnover goes in
    DC2, never in the memoir."""
    said = [row for row in answers if not row.kept and not is_turnover(marker_key(row.label))]
    if not said:
        return data
    labels = {marker_key(row.label) for row in said}
    roles = {PERSON_ROLES[row.key] for row in said if row.key in PERSON_ROLES}

    def others(part: str) -> list[dict[str, Any]]:
        return [f for f in data[part] if marker_key(f["label"]) not in labels]

    return data | {
        "management": [p for p in data["management"] if p["role"] not in roles],
        "commitments": others("commitments"),
        "other_facts": others("other_facts"),
        "dossier_answers": [{"label": row.label, "value": row.value} for row in said],
    }


def promises_of(db: Session, bid: Bid) -> list[Promise]:
    return promises_in(answers_of(db, bid).values())
