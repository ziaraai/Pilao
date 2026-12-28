import uuid
from collections.abc import Sequence
from datetime import UTC, date, datetime
from typing import Any

from sqlalchemy import literal, select
from sqlalchemy.orm import Session

from app.core.errors import ApiError
from app.db.models import (
    AuditLog,
    Bid,
    DceAnalysis,
    DceFile,
    DceUpload,
    DceVersion,
    File,
    GeneratedDocument,
    Memoir,
    Organization,
    Quote,
    User,
)
from app.domain import dashboard as rules
from app.domain.consultation import placeholder_title
from app.modules import has_module
from app.schemas.bids import BidIn, BidItemOut, BidOut, BidPatch, BidProgressOut
from app.services import bid_facts, dashboard
from app.services import files as files_svc
from app.services import pricing as pricing_svc
from app.services.crm_clients import ensure_bid_client
from app.services.dce_upload_parts import delete_parts
from app.services.missing import documents_missing
from app.services.quote_signature import made_from, signed_files
from app.services.tenders import release_matches
from app.services.to_fill import Board
from app.storage.objects import ObjectStorage

QUOTE_SENT = (
    "Le devis {}de ce dossier a été envoyé à son client : il ne s'efface pas. Archivez le dossier."
)
QUOTE_USED = (
    "Un contrat, un chantier ou une facture vient du devis {}de ce dossier : il ne s'efface pas. "
    "Archivez le dossier."
)


def create_bid(db: Session, user: User, data: BidIn) -> Bid:
    values = data.model_dump()
    sources: dict[str, Any] = {}
    if not values["title"]:  # a consultation started from its documents (25/11)
        values["title"] = placeholder_title(date.today())
        sources["title"] = {"auto": True}  # replaced by the title read in the documents
    bid = Bid(**values, facts_sources=sources, owner_user_id=user.id, status="to_review")
    if bid.deadline_at is not None:
        bid_facts.typed(bid, "deadline_at")  # by hand: another date read later is only proposed
    db.add(bid)
    db.flush()
    db.add(AuditLog(user_id=user.id, action="create", entity="bid", entity_id=bid.id))
    db.commit()
    return bid


def update_bid(db: Session, user: User, bid: Bid, data: BidPatch) -> Bid:
    changes: dict[str, Any] = data.model_dump(exclude_unset=True)
    if not user.can_see_prices:
        changes.pop("submitted_amount_cents", None)  # the offer keeps its amount (ADR-066)
    for key, value in changes.items():
        if value is None and key in ("title", "status"):
            continue  # mandatory fields cannot be cleared
        if getattr(bid, key) != value:
            setattr(bid, key, value)
            bid_facts.typed(bid, key)  # the user's own words now: a new reading keeps them
    if changes.get("status") == "won" and has_module(db.get_one(Organization, bid.org_id), "crm"):
        ensure_bid_client(db, bid)  # the buyer won becomes a client of the CRM (ADR-058)
    db.add(
        AuditLog(
            user_id=user.id,
            action="update",
            entity="bid",
            entity_id=bid.id,
            meta={"fields": sorted(changes)},
        )
    )
    db.commit()
    return bid


def list_items(db: Session, bids: Sequence[Bid]) -> list[BidItemOut]:
    return [
        BidItemOut(
            **BidOut.model_validate(bid).model_dump(),
            done=list(stands.done),
            next_step=stands.next_step,
            waiting=stands.waiting,
        )
        for bid, stands in zip(bids, map(rules.progress, dashboard.facts_of(db, bids)), strict=True)
    ]


def set_archived(db: Session, user: User, bid: Bid, archived: bool) -> Bid:
    """Put a dossier aside, or back among the others. Nothing of it is lost."""
    if (bid.archived_at is not None) == archived:
        return bid
    bid.archived_at = datetime.now(UTC) if archived else None
    action = "archive" if archived else "restore"
    db.add(AuditLog(user_id=user.id, action=action, entity="bid", entity_id=bid.id))
    db.commit()
    return bid


def refuse_if_quote_stays(db: Session, bid: Bid) -> None:
    """A quote its client received, or from which something was made, is never lost with its
    dossier (ADR-102): the same rule as in the list of quotes."""
    quote = db.scalar(  # its client may be signing it right now (ADR-093)
        select(Quote).where(Quote.bid_id == bid.id).with_for_update(),
        execution_options={"populate_existing": True},
    )
    if quote is None:
        return
    number = f"{quote.number} " if quote.number else ""
    # « Déposé », gagné or perdu: the company says that its client has it
    told = bid.status in ("submitted", "won", "lost") and quote.status == "ready"
    if quote.stage != "draft" or told:
        raise ApiError(409, "quote_sent", QUOTE_SENT.format(number))
    if made_from(db, quote):
        raise ApiError(409, "quote_used", QUOTE_USED.format(number))


def delete_bid(db: Session, user: User, bid: Bid, storage: ObjectStorage) -> None:
    """Delete the bid, its DCE versions, every extracted and deposited file, and S3 objects."""
    refuse_if_quote_stays(db, bid)
    versions = db.scalars(select(DceVersion).where(DceVersion.bid_id == bid.id)).all()
    file_ids: set[uuid.UUID] = {fid for v in versions for fid in v.source_file_ids}
    file_ids |= set(
        db.scalars(
            select(DceFile.file_id).where(DceFile.dce_version_id.in_([v.id for v in versions]))
        )
    )
    quote = db.scalar(select(Quote).where(Quote.bid_id == bid.id))  # ADR-052
    if quote is not None:
        file_ids |= {f for f in (quote.file_id, quote.docx_file_id, quote.zip_file_id) if f}
        file_ids |= set(signed_files(db, quote.id))  # ADR-093
    db.add(AuditLog(user_id=user.id, action="delete", entity="bid", entity_id=bid.id))
    release_matches(db, bid.id)  # its notice goes back to the watch list
    sending = db.scalars(select(DceUpload).where(DceUpload.bid_id == bid.id)).all()
    for upload in sending:  # a DCE on its way (ADR-065)
        delete_parts(upload, storage)
    db.delete(bid)  # cascades to dce_versions and dce_files
    db.commit()
    for file_id in file_ids:
        record = db.get(File, file_id)
        if record is not None:
            files_svc.delete_file(db, user, record, storage)


FORMS = (
    "dc1",
    "dc2",
    "staff_list",
    "equipment_list",
    "references_list",
    "planning",
    "commitment",  # the buyer's act (ADR-098)
)
EXPORTS = ("memoir_docx", "memoir_pdf", "bundle_zip")


def progress(db: Session, bid: Bid, sees_prices: bool) -> BidProgressOut:
    """Each step of the dossier, done or not: read from what exists, nothing stored."""

    def exists(*where: Any) -> bool:
        return db.scalar(select(literal(True)).where(*where).limit(1)) is not None

    analysis = db.scalars(
        select(DceAnalysis)
        .where(DceAnalysis.bid_id == bid.id, DceAnalysis.status == "ready")
        .order_by(DceAnalysis.created_at.desc())
    ).first()
    watch_points = ((analysis.data or {}).get("watch_points") or []) if analysis else []
    prices = pricing_svc.shown_price_files(db, bid)
    board = Board(db, bid, sees_prices)
    return BidProgressOut(
        dce_ready=exists(DceVersion.bid_id == bid.id, DceVersion.status == "ready"),
        analysis_ready=analysis is not None,
        memoir_ready=exists(Memoir.bid_id == bid.id, Memoir.status.in_(("ready", "exported"))),
        documents_ready=exists(
            GeneratedDocument.bid_id == bid.id,
            GeneratedDocument.status == "ready",
            GeneratedDocument.kind.in_(FORMS),
        ),
        exported=exists(
            GeneratedDocument.bid_id == bid.id,
            GeneratedDocument.status == "ready",
            GeneratedDocument.kind.in_(EXPORTS),
        ),
        blocking_points=sum(
            1 for w in watch_points if isinstance(w, dict) and w.get("severity") == "blocking"
        ),
        to_fill=board.count("todo"),
        to_confirm=board.count("ask"),
        documents_missing=documents_missing(db, bid),
        price_files=len(prices),
        prices_ready=pricing_svc.prices_ready(db, bid, prices),
    )
