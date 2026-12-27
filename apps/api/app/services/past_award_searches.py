"""« Qui a gagné avant », asked by a page (US-2.6, ADR-096): a search takes a few seconds, so
it runs in the background and its result is kept, one per notice for every company, one per
dossier opened without a notice. The page calls the same address until it is ready."""

import logging
import uuid
from datetime import UTC, datetime, timedelta
from typing import Literal, assert_never

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.core.errors import ApiError
from app.db.models import Bid, BidPastAwards, Tender, TenderPastAwards
from app.domain.past_awards import Award, Subject, ends_on
from app.schemas.auth import siret_ok
from app.schemas.past_awards import PastAwardOut, PastAwardsOut, WinnerOut
from app.services.past_awards import Reading, SourcesUnavailable, read, real_sources
from app.workers.queue import JobQueue

logger = logging.getLogger("pilao.past_awards")
KEPT = timedelta(days=7)
KEPT_PARTIAL = timedelta(hours=1)  # one of the two lists did not answer
LOST = timedelta(minutes=5)  # a search the queue never finished
Kind = Literal["tender", "bid"]
Kept = TenderPastAwards | BidPastAwards
Question = dict[str, str | None]


def for_tender(db: Session, tender: Tender, queue: JobQueue, again: bool = False) -> PastAwardsOut:
    question = {"title": tender.title, "buyer": tender.buyer_name}
    values = {"tender_id": tender.id}
    return _ask(db, "tender", tender.id, values, question, queue, again)


def for_bid(db: Session, bid: Bid, queue: JobQueue, again: bool = False) -> PastAwardsOut:
    if bid.kind != "tender":
        raise ApiError(404, "not_found", "Une demande de devis n'a pas de marché précédent.")
    tender = db.get(Tender, bid.tender_id) if bid.tender_id else None
    if tender is not None:
        return for_tender(db, tender, queue, again)
    if not bid.buyer_name:
        return PastAwardsOut(status="no_buyer")
    question: Question = {"title": bid.title, "buyer": bid.buyer_name}
    values = {"bid_id": bid.id, "org_id": bid.org_id}
    return _ask(db, "bid", bid.id, values, question, queue, again)


def _find(db: Session, kind: Kind, ref: uuid.UUID) -> Kept | None:
    match kind:
        case "tender":
            return db.scalar(
                select(TenderPastAwards)
                .where(TenderPastAwards.tender_id == ref)
                .with_for_update()
                .execution_options(populate_existing=True)
            )
        case "bid":
            return db.scalar(
                select(BidPastAwards)
                .where(BidPastAwards.bid_id == ref)
                .with_for_update()
                .execution_options(populate_existing=True)
            )
        case _:
            assert_never(kind)


def _fresh(row: Kept, question: Question, again: bool) -> bool:
    if row.question != question:
        return False
    age = datetime.now(UTC) - row.asked_at
    if row.status == "searching":
        return age < LOST
    if row.status == "error" or row.result.get("missing"):
        return not again and age < KEPT_PARTIAL
    return age < KEPT


def _ask(
    db: Session,
    kind: Kind,
    ref: uuid.UUID,
    values: dict[str, uuid.UUID],
    question: Question,
    queue: JobQueue,
    again: bool,
) -> PastAwardsOut:
    now = datetime.now(UTC)
    table = TenderPastAwards if kind == "tender" else BidPastAwards
    fresh = {"status": "searching", "asked_at": now, "question": question, "result": {}}
    # two people opening the same notice: one line, one search
    created = db.scalar(
        insert(table).values(**values, **fresh).on_conflict_do_nothing().returning(table.id)
    )
    row = _find(db, kind, ref)
    if row is None:  # deleted in between
        raise ApiError(404, "not_found", "Annonce introuvable.")
    if created is None and _fresh(row, question, again):
        db.commit()
        return _out(row)
    row.status, row.asked_at, row.question, row.result = "searching", now, question, {}
    db.commit()
    try:
        queue.enqueue_past_awards(kind, ref)
    except Exception:
        logger.exception("past awards: the queue did not take the search")
        row.status = "error"
        db.commit()
    return _out(row)


def _out(row: Kept) -> PastAwardsOut:
    return PastAwardsOut.model_validate({"status": row.status, **row.result})


# ---------- in the worker ----------------------------------------------------------------------


def run(db: Session, kind: Kind, ref: uuid.UUID) -> None:
    subject, idweb = _subject(db, kind, ref)
    result: dict[str, object] | None = None
    if subject is not None:
        db.commit()  # nothing is held while the lists answer
        try:
            result = _kept(read(subject, idweb, real_sources()))
        except SourcesUnavailable:
            logger.warning("past awards of %s %s: no list answered", kind, ref)
        except Exception:
            logger.exception("past awards of %s %s", kind, ref)
    row = _find(db, kind, ref)
    if row is None or row.status != "searching":
        db.rollback()
        return
    row.status = "error" if result is None else "ready"
    row.result = result or {}
    db.commit()


def _subject(db: Session, kind: Kind, ref: uuid.UUID) -> tuple[Subject | None, str | None]:
    if kind == "bid":
        bid = db.get(Bid, ref)
        return (Subject(bid.title, bid.buyer_name) if bid else None), None
    tender = db.get(Tender, ref)
    if tender is None:
        return None, None
    siret = tender.buyer_siret if siret_ok(tender.buyer_siret or "") else None
    subject = Subject(
        title=tender.title,
        buyer_name=tender.buyer_name,
        buyer_siret=siret,
        cpv_codes=tuple(tender.cpv_codes),
        published_on=tender.published_at.date() if tender.published_at else None,
    )
    return subject, tender.source_id if tender.source == "boamp" else None


def _kept(found: Reading) -> dict[str, object]:
    out = PastAwardsOut(
        status="ready",
        buyer_name=found.buyer_name,
        buyer_known=found.buyer_siren is not None,
        before=[_award(a) for a in found.before],
        others=[_award(a) for a in found.others],
        missing=list(found.missing),
    )
    return out.model_dump(mode="json", exclude={"status"})


def _award(a: Award) -> PastAwardOut:
    yearly = None
    if a.amount_cents is not None and a.months is not None and a.months > 12:
        yearly = round(a.amount_cents * 12 / a.months)
    return PastAwardOut(
        source=a.source,
        title=a.title,
        lot=a.lot,
        signed_on=a.signed_on,
        dated_by="notice" if a.by_notice else "contract",
        ends_on=ends_on(a.signed_on, a.months),
        months=a.months,
        published_amount_cents=a.amount_cents,
        published_yearly_cents=yearly,
        ceiling=a.ceiling,
        offers=a.offers,
        winners=[WinnerOut(name=w.name, siret=w.siret) for w in a.winners],
        url=a.url,
        note=a.note,
    )
