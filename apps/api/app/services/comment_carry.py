"""What a new analysis does of every comment of the company (ADR-074).

The AI is given the comments and answers each one; what the company corrected, set aside or
added does not depend on its goodwill: it is found again in the new sheet, by the line the
comment is about, and put back here. A page that came since the comment is the one thing that
can say otherwise: it wins over a correction read in the old DCE, never over the company's own
word, and it is always said.
"""

import hashlib
import logging
import uuid
from collections.abc import Sequence
from dataclasses import dataclass, replace
from datetime import datetime
from typing import TYPE_CHECKING, Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db.models import AnalysisComment, DceAnalysis, DceFile, DcePage, DceVersion
from app.domain import analysis_carry as rules
from app.domain import analysis_points as points

if TYPE_CHECKING:
    from app.services.dce_analysis import Doc

logger = logging.getLogger("pilao.comment_carry")

CONFLICT = (
    "Votre version est gardée. Mais une page du DCE arrivée depuis votre commentaire dit autre"
    " chose : vérifiez."
)
KEPT_AGAIN = "Votre version est gardée."
NEWER = "Le DCE a changé depuis votre commentaire : c'est ce qu'il dit maintenant qui est affiché."
GONE = (
    "La page qui le disait n'est plus dans le DCE, et la nouvelle analyse n'en parle plus :"
    " vérifiez."
)
REPLACED = "Un de vos commentaires plus récents l'emporte."
AGREES = "La nouvelle analyse vous donne raison."
NOT_PROVED = "Pilao n'a trouvé aucune page du DCE qui en parle : vérifiez."
SILENT = "La nouvelle analyse n'a pas répondu à ce commentaire : vérifiez ce point."


@dataclass(frozen=True)
class Answer:
    """What the new analysis says of one comment, its page already checked."""

    status: str  # applied | contradicted | not_found | replaced
    text: str
    item: str | None  # the line of its sheet that the comment is about
    source: dict[str, Any] | None


class _Dce:
    """The pages of the DCE of today, and since when Pilao has had each of them."""

    def __init__(self, db: Session, bid_id: uuid.UUID, docs: "list[Doc]") -> None:
        self._db = db
        self._pages: dict[tuple[str, int], tuple[str, dict[str, Any]]] = {}
        self._by_text: dict[str, dict[str, Any]] = {}
        for doc in docs:
            for page, text in doc.pages:
                source = {
                    "file": doc.name,
                    "page": page if doc.paginated else None,
                    "dce_file_id": str(doc.dce_file_id),
                }
                self._pages[(doc.name, page)] = (_print(text), source)
                self._by_text.setdefault(_print(text), source)
        self._since: dict[str, datetime] = {
            text: at
            for text, at in db.execute(
                select(func.md5(DcePage.text), func.min(DceFile.created_at))
                .join(DceFile, DceFile.id == DcePage.dce_file_id)
                .join(DceVersion, DceVersion.id == DceFile.dce_version_id)
                .where(DceVersion.bid_id == bid_id)
                .group_by(func.md5(DcePage.text))
            )
        }

    def came_since(self, value: Any, at: datetime) -> dict[str, Any] | None:
        """The first page cited by ``value`` that was not in the DCE at that time."""
        for source in rules.sources_of(value):
            known = self._pages.get((source["file"], source.get("page") or 1))
            if known is not None and self._since.get(known[0], at) > at:
                return known[1]
        return None

    def recite(self, value: Any) -> tuple[Any, bool]:
        """The value citing the files of today, and whether one of its pages is gone."""
        where = {id(s): self._today(s) for s in rules.sources_of(value)}
        return rules.recite(value, where), any(s is None for s in where.values())

    def _today(self, source: dict[str, Any]) -> dict[str, Any] | None:
        key = (source["file"], source.get("page") or 1)
        here = self._pages.get(key)
        if here is not None and here[1]["dce_file_id"] == source.get("dce_file_id"):
            return here[1]
        old = self._old_text(source)
        if old is None:
            return None
        if here is not None and here[0] == old:
            return here[1]
        return self._by_text.get(old)  # the same page, in another file or at another number

    def _old_text(self, source: dict[str, Any]) -> str | None:
        try:
            file_id = uuid.UUID(str(source.get("dce_file_id")))
        except ValueError:
            return None
        text = self._db.scalar(
            select(DcePage.text).where(
                DcePage.dce_file_id == file_id, DcePage.page == (source.get("page") or 1)
            )
        )
        return None if text is None else _print(text)


def _print(text: str) -> str:
    """As Postgres' md5(): only to recognise a page."""
    return hashlib.md5(text.encode(), usedforsecurity=False).hexdigest()


def carry(
    db: Session,
    analysis: DceAnalysis,
    data: dict[str, Any],
    docs: "list[Doc]",
    answers: dict[uuid.UUID, Answer],
) -> dict[str, Any]:
    """The new sheet with everything the company said in it; each comment says what became of
    it. Caller commits."""
    comments = db.scalars(
        select(AnalysisComment)
        .where(AnalysisComment.bid_id == analysis.bid_id, AnalysisComment.status != "reading")
        .order_by(AnalysisComment.created_at, AnalysisComment.id)
        .with_for_update()
        .execution_options(populate_existing=True)
    ).all()
    if not comments:
        return data
    work = _Carry(db, analysis, data, _Dce(db, analysis.bid_id, docs), _corrected_again(comments))
    answers = {**answers, **_replaced(comments, answers)}
    for comment in comments:
        work.follow(comment, answers.get(comment.id))
    logger.info(
        "analysis %s: %s", analysis.id, ", ".join(str(c.follow_up or c.verdict) for c in comments)
    )
    return work.data


def _replaced(
    comments: Sequence[AnalysisComment], answers: dict[uuid.UUID, Answer]
) -> dict[uuid.UUID, Answer]:
    """The company changed its mind: a later note on the same point, in the new sheet, wins over
    an earlier correction; so does one on the whole analysis, when the AI says so. The AI alone
    never undoes what the company said: without a later comment, its « replaced » is no answer."""
    out: dict[uuid.UUID, Answer] = {}
    for n, comment in enumerate(comments):
        answer = answers.get(comment.id)
        later = comments[n + 1 :]
        said = answer is not None and answer.status == "replaced"
        if said and not any(c.point in (comment.point, points.ALL) for c in later):
            out[comment.id] = Answer("silent", SILENT, None, None)
        elif comment.change is not None:
            for c in later:
                found = answers.get(c.id)
                if c.change is not None or found is None or found.status != "applied":
                    continue
                if _about(c) == _about(comment):
                    text = answer.text if said and answer is not None else REPLACED
                    out[comment.id] = Answer("replaced", text, found.item, None)
    return out


def _corrected_again(comments: Sequence[AnalysisComment]) -> set[uuid.UUID]:
    """The corrections of a line that a later comment corrected again, or set aside."""

    def line(comment: AnalysisComment, side: str) -> tuple[str, str] | None:
        row = (comment.change or {}).get(side)
        if not rules.is_item(comment.point, comment.item) or not isinstance(row, dict):
            return None
        return comment.point, rules.text_of(comment.point, row)

    return {
        comment.id
        for n, comment in enumerate(comments)
        if (now := line(comment, "after")) is not None
        and any(line(later, "before") == now for later in comments[n + 1 :])
    }


def _about(comment: AnalysisComment) -> tuple[Any, ...]:
    """The point, and the line of the list as it reads on the sheet the comment was last on."""
    if comment.item is None:
        # something forgotten: each one is its own point
        whole = None if comment.point != "watch_points" else comment.id
        return (comment.point, whole)
    after = (comment.change or {}).get("after")
    item = rules.key_of(comment.point, after) if isinstance(after, dict) else comment.item
    return (comment.point, item, comment.dce_analysis_id)


class _Carry:
    def __init__(
        self,
        db: Session,
        analysis: DceAnalysis,
        data: dict[str, Any],
        dce: _Dce,
        corrected_again: set[uuid.UUID],
    ) -> None:
        self.db, self.analysis, self.data, self.dce = db, analysis, data, dce
        self._corrected_again = corrected_again
        self._sheets: dict[uuid.UUID, dict[str, Any]] = {}
        self._taken: set[str] = set()  # numbers kept for a requirement that may come back

    def follow(self, comment: AnalysisComment, answer: Answer | None) -> None:
        if answer is not None and answer.status == "replaced":
            self._given_up(comment, answer)
        elif comment.change is None:
            self._word(comment, answer)
        elif not rules.is_item(comment.point, comment.item):
            self._rubric(comment, comment.change)
        elif comment.change["after"] is None:
            self._line_aside(comment, comment.change, answer)
        else:
            self._line(comment, comment.change, answer)
        comment.wider = False  # everything was read again with it

    # ---------- a correction --------------------------------------------------------------

    def _rubric(self, comment: AnalysisComment, change: dict[str, Any]) -> None:
        point = comment.point
        reading = points.read(self.data, point, None)
        wanted, lost = self.dce.recite(change["after"])
        differs = not rules.same(reading, wanted)
        page = self.dce.came_since(reading, _stood(comment)) if differs else None
        fixed = comment.verdict == "fixed" and not comment.set_aside
        if fixed and differs and (page or lost):
            self._newer(comment, change["after"], reading)
            return
        before = reading if differs else self._before(change, reading)
        value = None if comment.set_aside else (reading if fixed and lost else wanted)
        self.data, new = points.apply(self.data, point, None, value)
        self._carried(comment, {**new, "before": before}, page)

    def _line_aside(
        self, comment: AnalysisComment, change: dict[str, Any], answer: Answer | None
    ) -> None:
        rows = self._rows(comment.point)
        # « applied » without a line: it says it left it out
        left_out = "" if answer is not None and answer.status == "applied" else None
        at = self._place(comment, (answer.item if answer else None) or left_out)
        if at is not None:
            row = rows[at]
            page = None
            if not rules.same(row, change["before"]):
                page = self.dce.came_since(row, _stood(comment))
            self.data, new = points.apply(
                self.data, comment.point, rules.key_of(comment.point, row), None
            )
            self._carried(comment, new, page)
            return
        before = self.dce.recite(change["before"])[0]  # what « Annuler » gives back
        if comment.point == "requirements":
            before["ref"] = rules.next_ref(rows, self._taken)
            self._taken.add(before["ref"])
        place = min(change["place"], len(rows))
        self._carried(comment, {"before": before, "after": None, "place": place}, None)

    def _line(
        self, comment: AnalysisComment, change: dict[str, Any], answer: Answer | None
    ) -> None:
        point = comment.point
        wanted, lost = self.dce.recite(change["after"])
        fixed = comment.verdict == "fixed"
        at = self._place(comment, answer.item if answer else None)
        if at is None:
            if comment.id in self._corrected_again:  # the later one puts the line back
                self._given_up(comment, Answer("replaced", REPLACED, None, None))
                return
            if fixed and lost:
                comment.verdict, comment.follow_up, comment.answer = "kept", "gone", GONE
                comment.proposed, comment.change = rules.unsourced(change["after"]), None
                comment.source = None
                return
            if point == "requirements":
                wanted["ref"] = rules.next_ref(self._rows(point), self._taken)
            self.data, new = points.add(self.data, point, wanted)
            self._carried(comment, new, None)
            return
        row = self._rows(point)[at]
        if point == "requirements":
            wanted["ref"] = row["ref"]
        differs = not rules.same(row, wanted)
        page = self.dce.came_since(row, _stood(comment)) if differs else None
        if fixed and differs and (page or lost):
            self._newer(comment, wanted, row)
            return
        if fixed and lost:
            wanted["source"] = row["source"]  # the page that says it today
        before = row if differs else self._before(change, row)
        self.data, new = points.apply(self.data, point, rules.key_of(point, row), wanted)
        self._carried(comment, {**new, "before": before}, page)

    def _before(self, change: dict[str, Any], reading: Any) -> Any:
        """The new analysis agrees: « Annuler » still gives back what was there before the
        correction, unless its page left the DCE."""
        before, lost = self.dce.recite(change["before"])
        if lost:
            return reading
        if isinstance(before, dict) and isinstance(reading, dict) and "ref" in reading:
            before["ref"] = reading["ref"]
        return before

    def _carried(
        self, comment: AnalysisComment, change: dict[str, Any], page: dict[str, Any] | None
    ) -> None:
        comment.change, comment.dce_analysis_id = change, self.analysis.id
        comment.follow_up = "conflict" if page is not None else "carried"
        if page is not None:
            comment.answer, comment.source = CONFLICT, page
        elif comment.answer == CONFLICT:
            comment.answer, comment.source = KEPT_AGAIN, None
        if comment.item is None:
            return
        row = change["after"] or change["before"]
        comment.item = rules.key_of(comment.point, row)
        if comment.point == "requirements":
            self._label(comment, row["ref"] if change["after"] else None)

    def _newer(self, comment: AnalysisComment, mine: Any, reading: Any) -> None:
        """The DCE of today says otherwise, on a page the correction did not know: it wins until
        the company insists."""
        comment.verdict, comment.follow_up, comment.answer = "kept", "newer", NEWER
        comment.proposed, comment.change = rules.unsourced(mine), None
        comment.source = next(iter(rules.sources_of(reading)), None)
        comment.dce_analysis_id = self.analysis.id
        if rules.is_item(comment.point, comment.item):
            comment.item = rules.key_of(comment.point, reading)
            if comment.point == "requirements":
                self._label(comment, comment.item)

    def _given_up(self, comment: AnalysisComment, answer: Answer) -> None:
        comment.status, comment.error = "done", None
        located = replace(answer, status="applied")
        comment.verdict = "noted"
        self._word(comment, located)  # finds its line by what it had corrected
        comment.change, comment.proposed, comment.set_aside = None, None, False
        comment.follow_up = "replaced"

    # ---------- a comment without a correction ----------------------------------------------

    def _word(self, comment: AnalysisComment, answer: Answer | None) -> None:
        if comment.status == "error":  # its review failed: the whole analysis has read it now
            comment.status, comment.error, comment.verdict = "done", None, "noted"
        row = None
        if comment.item is not None:
            at = self._place(comment, answer.item if answer else None)
            if at is not None:
                row = self._rows(comment.point)[at]
                comment.item = rules.key_of(comment.point, row)
                if comment.point == "requirements":
                    self._label(comment, comment.item)
        if comment.item is None or row is not None:  # else it is no longer under any line
            comment.dce_analysis_id = self.analysis.id
        if comment.verdict == "kept":
            self._refused(comment, row, answer)
        elif comment.verdict == "answered":
            if answer is not None and answer.status == "applied":
                self._answered(comment, answer)
        else:
            self._answered(comment, answer)

    def _answered(self, comment: AnalysisComment, answer: Answer | None) -> None:
        comment.verdict = "noted"
        comment.follow_up = answer.status if answer is not None else "silent"
        comment.answer = answer.text if answer is not None else SILENT
        comment.source = answer.source if answer is not None else None

    def _refused(
        self, comment: AnalysisComment, row: dict[str, Any] | None, answer: Answer | None
    ) -> None:
        """The DCE said otherwise and the company did not insist: the new analysis may agree
        with it; else it still can."""
        said = answer.status if answer is not None else None
        if comment.item is not None:
            # a line not found again proves nothing by itself: the analysis has to say so
            right = said == "applied" if row is None else rules.same(row, comment.proposed)
            if row is not None and isinstance(comment.proposed, dict) and "ref" in row:
                comment.proposed = {**comment.proposed, "ref": row["ref"]}
        elif comment.point == "watch_points":  # something forgotten: now in the sheet?
            right = self._place(comment, answer.item if answer else None) is not None
        else:
            wanted = points.NO_VISIT if comment.set_aside else comment.proposed
            right = rules.same(points.read(self.data, comment.point, None), wanted)
        if right:
            comment.verdict, comment.proposed, comment.set_aside = "noted", None, False
            comment.follow_up = "applied"
            comment.answer = answer.text if answer and said == "applied" else AGREES
            comment.source = answer.source if answer and said == "applied" else None
            return
        comment.follow_up = "contradicted" if row is not None or comment.item is None else said
        if answer is not None and said == "contradicted":
            comment.answer, comment.source = answer.text, answer.source
        elif comment.follow_up is None:
            comment.follow_up, comment.answer, comment.source = "silent", SILENT, None

    # ---------- which line -------------------------------------------------------------------

    def _rows(self, point: str) -> list[dict[str, Any]]:
        rows: list[dict[str, Any]] = self.data.get(point) or []
        return rows

    def _place(self, comment: AnalysisComment, named: str | None) -> int | None:
        point, change = comment.point, comment.change or {}
        given = [comment.subject, change.get("before"), change.get("after"), comment.proposed]
        about = [row for row in given if isinstance(row, dict)]
        if not about and comment.item is None:
            return None
        if not about:  # a comment from before ADR-074
            key = points.POINTS[point].item_key
            text = points.bare_label(comment.label)
            about = [{"text" if key == "ref" else str(key): text}]
        mine = {rules.text_of(point, row) for row in about}
        others = [
            r for r in self._sheet(comment).get(point) or [] if rules.text_of(point, r) not in mine
        ]
        return rules.find(self._rows(point), point, about, others, named)

    def _sheet(self, comment: AnalysisComment) -> dict[str, Any]:
        """The sheet it was last seen on: its other lines are not ours."""
        found = comment.dce_analysis_id
        if found is None:
            return {}
        if found not in self._sheets:
            old = self.db.get(DceAnalysis, found)
            self._sheets[found] = (old.data if old is not None else None) or {}
        return self._sheets[found]

    def _label(self, comment: AnalysisComment, ref: str | None) -> None:
        text = points.bare_label(comment.label)
        comment.label = points.numbered(ref, text) if ref else text


def _stood(comment: AnalysisComment) -> datetime:
    """The last time the company said it, knowing the DCE of that day."""
    return comment.confirmed_at or comment.created_at
