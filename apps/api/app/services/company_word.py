"""What a company said of a market, for every analysis of its dossier (ADR-068): read by the
analysis (``dce_analysis``) and by the review of one point (``analysis_comments``)."""

import uuid
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import AnalysisComment, DceAnalysis
from app.domain import analysis_points as points


def tagless(text: str) -> str:
    """What someone typed cannot open or close a tag of the prompt."""
    return text.replace("<", "‹")


def comments_of(db: Session, bid_id: uuid.UUID) -> list[AnalysisComment]:
    return list(
        db.scalars(
            select(AnalysisComment)
            .where(AnalysisComment.bid_id == bid_id)
            .order_by(AnalysisComment.created_at, AnalysisComment.id)
        )
    )


def _lasting(comment: AnalysisComment) -> bool:
    """A comment that says something of the market: not a question, not a refused one."""
    return comment.status == "done" and (comment.change is not None or comment.verdict == "noted")


def for_prompt(db: Session, bid_id: uuid.UUID, without: uuid.UUID | None = None) -> str:
    """What the company already said, for an analysis or a review."""
    lines = [
        f"- {tagless(c.label)} : « {tagless(c.text)} »"
        + (" (mis de côté : ne concerne pas l'entreprise)" if c.set_aside else "")
        for c in comments_of(db, bid_id)
        if c.id != without and _lasting(c)
    ]
    return "\n".join(lines) or "(aucun)"


def put_back(db: Session, analysis: DceAnalysis, data: dict[str, Any]) -> dict[str, Any]:
    """After a new analysis: the rubrics the company stated itself and the visit it set aside,
    over what was read (one item of a list is left to the AI, which was given the comment).
    Caller commits."""
    for comment in comments_of(db, analysis.bid_id):
        whole = comment.item is None and comment.point not in ("watch_points", points.ALL)
        own = comment.verdict == "company" or comment.set_aside
        if comment.change is None or not (own and whole):
            continue
        value = None if comment.set_aside else comment.change["after"]
        data, comment.change = points.apply(data, comment.point, None, value)
        comment.dce_analysis_id = analysis.id
    return data
