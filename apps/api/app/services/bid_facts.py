"""The dossier follows what its DCE says and what the company says of it (ADR-075).

The date, the buyer and the title of a dossier come from the notice, long before the DCE is read.
A postponement read in the DCE, or a point the company corrects in a comment, is applied here;
``facts_sources`` keeps, for each of these facts, who changed it last, the page, and what it was
before, so that one click gives it back. Callers commit.
"""

from datetime import UTC, datetime
from typing import Any

from sqlalchemy import ColumnElement, and_, select
from sqlalchemy.orm import Session

from app.core.errors import ApiError
from app.db.models import AnalysisComment, AuditLog, Bid, DceAnalysis, User
from app.domain.deadlines import differs, follows, parse_datetime
from app.schemas.bids import DeadlineNoteOut, DeadlineTake, SourceOut

DATE = "deadline_at"
STATUS = "status"
OPEN_STATUSES = ("to_review", "in_progress")
# the points of the analysis that are also facts of the dossier
FACTS = {"submission_deadline": DATE, "buyer_name": "buyer_name", "title": "title"}
MAX_TEXT = 300
NOTHING = "Il n'y a pas d'autre date à prendre : elle a changé entre-temps."


def is_open() -> ColumnElement[bool]:
    """Still to be answered: not submitted, not dropped, not put aside (ADR-102)."""
    return and_(Bid.status.in_(OPEN_STATUSES), Bid.archived_at.is_(None))


def _read(data: dict[str, Any] | None, key: str) -> dict[str, Any]:
    """A sourced value of the analysis: ``{"value": …, "source": …}``, or nothing."""
    found = ((data or {}).get("key_info") or {}).get(key)
    return found if isinstance(found, dict) else {}


def _date_in(data: dict[str, Any] | None) -> datetime | None:
    value = _read(data, "submission_deadline").get("value")
    return parse_datetime(value if isinstance(value, str) else None)


def _mark(bid: Bid, field: str) -> dict[str, Any]:
    known = (bid.facts_sources or {}).get(field)
    return known if isinstance(known, dict) else {}


def _set(bid: Bid, field: str, value: Any, mark: dict[str, Any] | None) -> None:
    setattr(bid, field, value)
    sources = {k: v for k, v in (bid.facts_sources or {}).items() if k != field}
    bid.facts_sources = {**sources, field: mark} if mark else sources  # a new object: JSONB


def _plain(value: Any) -> Any:
    return value.isoformat() if isinstance(value, datetime) else value


def _move(bid: Bid, field: str, value: Any, by: str, **more: Any) -> None:
    former = getattr(bid, field)
    mark = {"by": by, "at": datetime.now(UTC).isoformat(), "former": _plain(former), **more}
    _set(bid, field, value, mark)


def _decided_by(bid: Bid) -> str | None:
    """Who set the date of today: the platform also when its last check showed this very one."""
    by = _mark(bid, DATE).get("by")
    shown = parse_datetime((bid.dce_watch or {}).get(DATE))
    if by is None and shown is not None and not differs(shown, bid.deadline_at):
        return "platform"
    return by


# ---------- the DCE, the platform, the notice ----------------------------------------------


def follow_dce(bid: Bid, data: dict[str, Any]) -> None:
    """After an analysis: what is empty is filled, a postponement is applied."""
    buyer = _read(data, "buyer_name").get("value")
    if buyer and not bid.buyer_name:
        bid.buyer_name = str(buyer)[:MAX_TEXT]
    read = _date_in(data)
    if read is not None and follows(bid.deadline_at, read, _decided_by(bid)):
        _move(bid, DATE, read, "dce", source=_read(data, "submission_deadline").get("source"))


def follow_platform(bid: Bid, shown: datetime, even_typed: bool = False) -> None:
    """The date the buyer's platform shows: the authority, in both directions."""
    typed = _mark(bid, DATE).get("by") == "user" and not even_typed
    if differs(bid.deadline_at, shown) and not typed:
        _move(bid, DATE, shown, "platform")


def follow_notice(bid: Bid, old: datetime | None, new: datetime | None) -> None:
    """A corrected notice: the dossier that had its date follows, and a postponement further
    than the one read in the DCE counts too."""
    if not differs(bid.deadline_at, new):
        return
    same = bid.deadline_at is None or not differs(bid.deadline_at, old)
    if same or (new is not None and follows(bid.deadline_at, new, _decided_by(bid))):
        _move(bid, DATE, new, "notice")


# ---------- a comment on the analysis ------------------------------------------------------


def follow_comment(bid: Bid, comment: AnalysisComment, new: dict[str, Any]) -> None:
    """A point the company corrected: the dossier says the same, whatever it said before."""
    field = FACTS.get(comment.point)
    if field is None:
        return
    said = _read(new, comment.point)
    value: Any = (
        _date_in(new) if field == DATE else (str(said.get("value") or "")[:MAX_TEXT] or None)
    )
    current = getattr(bid, field)
    same = not differs(current, value) if field == DATE else current == value
    if value is None or same:
        return
    before = {k: v for k, v in _mark(bid, field).items() if k != "before"}
    more = {"comment_id": str(comment.id), "source": said.get("source"), "before": before}
    _move(bid, field, value, "comment", **more)


def forget_comment(
    bid: Bid, comment: AnalysisComment, old: dict[str, Any], new: dict[str, Any]
) -> None:
    """« Annuler »: the dossier as before the comment, then what the DCE says is looked at again."""
    field = FACTS.get(comment.point)
    if field is None:
        return
    mark = _mark(bid, field)
    if mark.get("comment_id") == str(comment.id):
        former = mark.get("former")
        value = parse_datetime(former) if field == DATE else former
        if value is not None or field != "title":
            _set(bid, field, value, mark.get("before") or None)
    elif not mark:  # corrected before the marks existed: it had the value of the sheet
        value = _date_in(old) if field == DATE else _read(old, comment.point).get("value")
        back = _date_in(new) if field == DATE else _read(new, comment.point).get("value")
        if back and getattr(bid, field) == value:
            _set(bid, field, back, None)
    follow_dce(bid, new)


# ---------- what the user sees and decides --------------------------------------------------


def typed(bid: Bid, field: str) -> None:
    """The user's own words: only they change them again."""
    if field == STATUS:
        _set(bid, field, bid.status, {"by": "user"})
    elif bid.kind == "consultation":  # its facts keep their page, or nothing (ADR-056)
        _set(bid, field, getattr(bid, field), None)
    elif field in FACTS.values():
        _set(bid, field, getattr(bid, field), {"by": "user", "at": datetime.now(UTC).isoformat()})


def begun(bid: Bid) -> None:
    """The company answers this tender: « À étudier » becomes « En cours » by itself, unless the
    company chose the state itself (ADR-102)."""
    if bid.status == "to_review" and _mark(bid, STATUS).get("by") != "user":
        bid.status = "in_progress"


def _latest(db: Session, bid: Bid) -> DceAnalysis | None:
    return db.scalars(
        select(DceAnalysis)
        .where(DceAnalysis.bid_id == bid.id, DceAnalysis.status == "ready")
        .order_by(DceAnalysis.created_at.desc())
    ).first()


def _source(value: Any) -> SourceOut | None:
    if not isinstance(value, dict):
        return None
    try:
        return SourceOut.model_validate(value)
    except ValueError:
        return None


def deadline_note(db: Session, bid: Bid) -> DeadlineNoteOut | None:
    """What to say of the date: moved (and from which one), or another one in the DCE."""
    if bid.kind == "consultation":
        return None
    mark = _mark(bid, DATE)
    analysis = _latest(db, bid)
    if analysis is not None:
        read = _date_in(analysis.data)
        at = parse_datetime(mark.get("at"))
        settled = at is not None and at >= analysis.created_at  # decided since this analysis
        refused = parse_datetime(mark.get("refused"))
        if (
            read is not None
            and differs(read, bid.deadline_at)
            and not settled
            and (refused is None or differs(read, refused))
        ):
            source = _source(_read(analysis.data, "submission_deadline").get("source"))
            return DeadlineNoteOut(
                state="differs", by=_decided_by(bid), former=None, read=read, source=source
            )
    former = parse_datetime(mark.get("former"))
    if former is None or mark.get("by") in (None, "user") or not differs(former, bid.deadline_at):
        return None
    return DeadlineNoteOut(
        state="moved", by=mark["by"], former=former, read=None, source=_source(mark.get("source"))
    )


def take_deadline(db: Session, user: User, bid: Bid, which: DeadlineTake) -> Bid:
    """The date the user chooses: the DCE's, the former one, or the one the dossier has."""
    analysis = _latest(db, bid)
    read = _date_in(analysis.data) if analysis is not None else None
    if which == "dce":
        if analysis is None or read is None or not differs(read, bid.deadline_at):
            raise ApiError(409, "no_other_deadline", NOTHING)
        source = _read(analysis.data, "submission_deadline").get("source")
        _move(bid, DATE, read, "dce", source=source)
    else:
        value = bid.deadline_at
        if which == "former":
            value = parse_datetime(_mark(bid, DATE).get("former"))
            if value is None:
                raise ApiError(409, "no_other_deadline", NOTHING)
        now = datetime.now(UTC).isoformat()
        _set(bid, DATE, value, {"by": "user", "at": now, "refused": _plain(read)})
    db.add(
        AuditLog(
            user_id=user.id,
            action="update",
            entity="bid",
            entity_id=bid.id,
            meta={"fields": [DATE], "take": which},
        )
    )
    db.commit()
    return bid
