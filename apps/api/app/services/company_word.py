"""What a company said of a market, as the AI reads it (ADR-068, ADR-074): given to every
analysis of the dossier (``dce_analysis``) and to the review of one point
(``analysis_comments``). What a new analysis does of it: ``comment_carry``."""

import json
import uuid
from dataclasses import dataclass, field
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import AnalysisComment, Bid, MemoirComment
from app.domain import analysis_carry as carry
from app.domain import analysis_points as points
from app.domain.lots import ALL

FILE_SAID = 3_000  # of a file given for a chapter of the memoir
MAX_VALUE = 1_500  # a long list is put back by Pilao: the AI is only told so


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


@dataclass(frozen=True)
class Said:
    """The comments as given to the AI, and which one each number is."""

    text: str
    numbers: dict[str, uuid.UUID] = field(default_factory=dict)
    # the pages they speak of: given first when the DCE is too long
    pages: frozenset[tuple[str, int]] = frozenset()
    lots: str | None = None  # the lots it answers, chosen on the dossier (ADR-107)


def bare(value: Any) -> Any:
    """The value without what only the server needs (the id of the cited file, a number)."""
    if isinstance(value, dict):
        return {k: bare(v) for k, v in value.items() if k not in ("dce_file_id", "ref")}
    return [bare(v) for v in value] if isinstance(value, list) else value


def _page(source: dict[str, Any] | None) -> str:
    if source is None:
        return ""
    page = source.get("page")
    return f" ({source['file']}, page {page})" if page else f" ({source['file']})"


def _settled(comment: AnalysisComment) -> str:
    """What is already known of this comment: the AI does not decide it a second time."""
    if comment.change is not None:
        after = comment.change["after"]
        if comment.set_aside:
            return "déjà réglé : ce point ne concerne pas l'entreprise, il est laissé de côté."
        value = json.dumps(bare(after), ensure_ascii=False)
        if len(value) > MAX_VALUE:
            return "déjà réglé : Pilao remet la version corrigée."
        return f"déjà réglé, le point s'écrit maintenant : {tagless(value)}"
    if comment.verdict == "kept":
        return (
            f"à la relecture, le DCE disait autre chose{tagless(_page(comment.source))} :"
            f" « {tagless(comment.answer or '')} »"
        )
    if comment.verdict == "answered" and comment.answer:
        return f"déjà répondu : « {tagless(comment.answer)} »"
    return ""


def _answers(lots: str) -> str:
    """The choice made on the dossier, without a number: it is no comment to answer."""
    if lots == ALL:
        return "L'entreprise répond à tous les lots."
    named = [tagless(" ".join(lot.split())) for lot in lots.split(";")]
    which = "aux lots suivants" if len(named) > 1 else "au lot suivant"
    return f"L'entreprise répond seulement {which} : {' ; '.join(named)}"


def said(db: Session, bid_id: uuid.UUID, without: uuid.UUID | None = None) -> Said:
    """Every comment, the oldest first: also one whose review failed, one the DCE contradicts
    and one that waits for this analysis."""
    lots = db.scalar(select(Bid.lot_label).where(Bid.id == bid_id))
    lines = [_answers(lots)] if lots else []
    numbers: dict[str, uuid.UUID] = {}
    pages: set[tuple[str, int]] = set()
    for comment in comments_of(db, bid_id):
        if comment.id == without:
            continue
        number = f"C{len(numbers) + 1}"
        numbers[number] = comment.id
        kind = "Exigence du CCTP : " if comment.point == "requirements" else ""
        label = f"{kind}{points.bare_label(comment.label)}"
        text = " ".join(comment.text.split())  # one line: a new line starts a new comment
        lines.append(f"{number} · {tagless(label)} : « {tagless(text)} »")
        if known := _settled(comment):
            lines.append(f"   → {known}")
        for source in carry.sources_of([comment.subject, comment.change, comment.source]):
            pages.add((source["file"], source.get("page") or 1))
    return Said("\n".join(lines) or "(aucun)", numbers, frozenset(pages), lots)


def said_of_chapter(db: Session, bid_id: uuid.UUID, chapter: str) -> str:
    """What the company had changed in this chapter of the memoir (ADR-078): a new version of
    it keeps that. One taken back is not said again."""
    comments = db.scalars(
        select(MemoirComment)
        .where(
            MemoirComment.bid_id == bid_id,
            MemoirComment.chapter == chapter,
            MemoirComment.outcome == "changed",
            MemoirComment.undone.is_(False),
        )
        .order_by(MemoirComment.created_at, MemoirComment.id)
    )
    lines = []
    for comment in comments:
        about = " ".join((comment.passage or "").split())[:300]
        text = " ".join(comment.text.split())
        line = f"Sur ce chapitre{f' (« {tagless(about)} »)' if about else ''} : « {tagless(text)} »"
        if comment.document:  # the file given with it (ADR-106)
            read = " ".join(comment.document["text"].split())[:FILE_SAID]
            line += (
                f" ; le document donné, « {tagless(comment.document['name'])} » : {tagless(read)}"
            )
        lines.append(line)
    return "".join(f"\n{line}" for line in lines[-20:])
