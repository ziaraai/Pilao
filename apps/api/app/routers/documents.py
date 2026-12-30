import uuid
from dataclasses import asdict
from typing import Annotated

from fastapi import APIRouter, Depends
from sqlalchemy import select

from app.core.deps import CurrentAuth, ScopedDb, require_module
from app.core.errors import ApiError
from app.db.models import Bid, DceFile, File, GeneratedDocument, Memoir
from app.domain.commitment import act_lot
from app.domain.form_lines import goes_to_profile, hint
from app.domain.missing import classify
from app.exports.dc_forms import FORMS
from app.exports.docx_builder import Line
from app.schemas.documents import (
    ChapterToComplete,
    CommitmentAmountOut,
    CommitmentOut,
    DocumentAnswersIn,
    DocumentKindOut,
    DocumentLineOut,
    ExportCheckOut,
    ExportIn,
    GeneratedDocumentOut,
    MissingRequirement,
    PiecePartOut,
    RequiredPieceOut,
)
from app.services import commitment, document_answers, exports, required_pieces
from app.services import documents as svc
from app.services.missing import latest_documents
from app.storage.objects import ObjectStorage, get_storage
from app.workers.queue import JobQueue, get_job_queue

router = APIRouter(tags=["documents"], dependencies=[Depends(require_module("reponse"))])
Storage = Annotated[ObjectStorage, Depends(get_storage)]
Queue = Annotated[JobQueue, Depends(get_job_queue)]

DESCRIPTIONS = {
    "dc1": "Lettre de candidature : acheteur, objet, identité, engagements à cocher et signer.",
    "dc2": "Déclaration du candidat : identité, chiffre d'affaires, moyens, preuves disponibles.",
    "staff_list": "Personnel et qualifications déclarés dans votre profil.",
    "equipment_list": "Matériel déclaré dans votre profil.",
    "references_list": "Vos références, celles retenues pour le mémoire en premier.",
    "planning": "Étapes du marché avec les dates connues du DCE, le reste à compléter.",
}


def _bid(db: ScopedDb, bid_id: uuid.UUID) -> Bid:
    bid = db.get(Bid, bid_id)
    if bid is None:
        raise ApiError(404, "not_found", "Dossier introuvable.")
    return bid


def line_out(line: Line) -> DocumentLineOut:
    known = hint(line.key)
    return DocumentLineOut(
        key=line.key,
        label=line.label,
        value=line.value,
        source=line.source,
        answered=line.answered,
        options=list(line.options),
        several=line.several,
        drawer=classify(line.text),
        help=known.help if known else None,
        example=known.example if known else None,
        profile=goes_to_profile(line.key),
    )


def document_out(db: ScopedDb, doc: GeneratedDocument, sees_prices: bool) -> GeneratedDocumentOut:
    hidden = doc.priced and not sees_prices
    record = db.get(File, doc.file_id) if doc.file_id and not hidden else None
    return GeneratedDocumentOut(
        id=doc.id,
        kind=doc.kind,
        status=doc.status,
        error=doc.error,
        file_id=record.id if record else None,
        filename=record.filename if record else None,
        size_bytes=record.size_bytes if record else None,
        to_complete=doc.to_complete,
        warnings=doc.warnings,
        memoir_id=doc.memoir_id,
        created_at=doc.created_at,
        lines=(
            [line_out(line) for line in document_answers.shown_lines(doc, sees_prices)]
            if doc.kind in (*FORMS, commitment.KIND) and doc.status == "ready"
            else []
        ),
        pages=(doc.meta or {}).get("pages"),
        prices_hidden=hidden,
    )


@router.get("/bids/{bid_id}/documents")
def list_documents(bid_id: uuid.UUID, ctx: CurrentAuth, db: ScopedDb) -> list[DocumentKindOut]:
    """US-4.5: the pre-filled documents of the bid, with the latest version of each."""
    latest = latest_documents(db, _bid(db, bid_id))
    return [
        DocumentKindOut(
            kind=kind,
            label=label,
            description=DESCRIPTIONS[kind],
            latest=(
                document_out(db, latest[kind], ctx.user.can_see_prices) if kind in latest else None
            ),
        )
        for kind, (label, _) in FORMS.items()
    ]


@router.put("/bids/{bid_id}/documents/answers")
def answer_lines(
    bid_id: uuid.UUID, data: DocumentAnswersIn, ctx: CurrentAuth, db: ScopedDb, storage: Storage
) -> list[DocumentKindOut]:
    """ADR-078: what was missing, answered: written in every document that asks for it, which is
    made again at once (free). ``answer: null`` takes an answer back. All of them, or none."""
    said = [document_answers.Said(a.key, a.answer, a.keep) for a in data.answers]
    document_answers.answer(db, ctx.org, ctx.user, _bid(db, bid_id), said, storage)
    return list_documents(bid_id, ctx, db)


@router.post("/bids/{bid_id}/documents/{kind}", status_code=201)
def generate_document(
    bid_id: uuid.UUID, kind: str, ctx: CurrentAuth, db: ScopedDb, storage: Storage
) -> GeneratedDocumentOut:
    """Build the document now from the profile and the analysed DCE (a few milliseconds)."""
    doc = svc.generate_form(db, ctx.org, ctx.user, _bid(db, bid_id), kind, storage)
    return document_out(db, doc, ctx.user.can_see_prices)


def _act_out(
    db: ScopedDb, bid: Bid, act: DceFile, doc: GeneratedDocument | None, sees_prices: bool
) -> CommitmentOut:
    amount = commitment.amount_of(db, bid, act, doc) if doc is not None and sees_prices else None
    typed = (
        document_answers.AMOUNT_KEY if document_answers.AMOUNT_KEY in bid.document_answers else None
    )
    return CommitmentOut(
        dce_file_id=act.id,
        file_id=act.file_id,
        name=act.path.rsplit("/", 1)[-1],
        lot=act_lot(act.path),
        other_lot=commitment.other_lot(bid, act),
        latest=document_out(db, doc, sees_prices) if doc is not None else None,
        amount=(
            CommitmentAmountOut(**asdict(amount), typed_key=typed) if amount is not None else None
        ),
        notes=list(doc.meta.get("notes") or []) if doc is not None else [],
    )


@router.get("/bids/{bid_id}/commitments")
def list_commitments(bid_id: uuid.UUID, ctx: CurrentAuth, db: ScopedDb) -> list[CommitmentOut]:
    """ADR-098: the « actes d'engagement » of the DCE, filled or not."""
    bid = _bid(db, bid_id)
    acts = commitment.acts_of(db, bid)
    made = commitment.made(db, bid, acts)
    return [_act_out(db, bid, act, made.get(act.id), ctx.user.can_see_prices) for act in acts]


@router.post("/bids/{bid_id}/commitments/{dce_file_id}", status_code=201)
def fill_commitment(
    bid_id: uuid.UUID, dce_file_id: uuid.UUID, ctx: CurrentAuth, db: ScopedDb, storage: Storage
) -> CommitmentOut:
    """Fill the buyer's own act now, from the profile, the price file and the answers (free)."""
    bid = _bid(db, bid_id)
    act = commitment.find(db, bid, dce_file_id)
    doc = commitment.generate(db, ctx.org, ctx.user, bid, act, storage)
    return _act_out(db, bid, act, doc, ctx.user.can_see_prices)


@router.get("/bids/{bid_id}/pieces")
def list_pieces(bid_id: uuid.UUID, ctx: CurrentAuth, db: ScopedDb) -> list[RequiredPieceOut]:
    """ADR-098: the pieces the RC asks for, and where each one stands."""
    pieces = required_pieces.pieces_of(db, ctx.org, _bid(db, bid_id), ctx.user.can_see_prices)
    return [
        RequiredPieceOut(
            name=p.name,
            phase=p.phase,
            state=p.state,
            parts=[PiecePartOut(**asdict(part)) for part in p.parts],
        )
        for p in pieces
    ]


def _memoir(db: ScopedDb, memoir_id: uuid.UUID) -> Memoir:
    memoir = db.get(Memoir, memoir_id)
    if memoir is None:
        raise ApiError(404, "not_found", "Mémoire introuvable.")
    return memoir


@router.get("/memoirs/{memoir_id}/export-check")
def export_check(memoir_id: uuid.UUID, db: ScopedDb) -> ExportCheckOut:
    """US-4.6 CA4: what remains before exporting, shown to the user first."""
    memoir = _memoir(db, memoir_id)
    check = exports.export_check(db, memoir)
    return ExportCheckOut(
        warnings=check.warnings,
        to_complete=[
            ChapterToComplete(section_id=s.id, title=s.title, items=items)
            for s, items in check.to_complete
        ],
        missing_requirements=[MissingRequirement(ref=r.ref, text=r.text) for r in check.missing],
        not_drafted=check.not_drafted,
        conformity_status=check.conformity_status,
        estimated_pages=check.pages,
        max_pages=check.max_pages,
        frame_file=exports.frame_name(db, memoir.bid_id),
    )


@router.post("/memoirs/{memoir_id}/exports", status_code=202)
def request_export(
    memoir_id: uuid.UUID, data: ExportIn, ctx: CurrentAuth, db: ScopedDb, queue: Queue
) -> GeneratedDocumentOut:
    """Word, PDF or complete ZIP, built in the background: poll the returned document."""
    doc = exports.request_export(
        db, ctx.user, _memoir(db, memoir_id), data.format, data.acknowledge_warnings, queue
    )
    return document_out(db, doc, ctx.user.can_see_prices)


@router.get("/memoirs/{memoir_id}/exports")
def list_exports(
    memoir_id: uuid.UUID, ctx: CurrentAuth, db: ScopedDb
) -> list[GeneratedDocumentOut]:
    memoir = _memoir(db, memoir_id)
    return [
        document_out(db, d, ctx.user.can_see_prices)
        for d in db.scalars(
            select(GeneratedDocument)
            .where(GeneratedDocument.memoir_id == memoir.id)
            .order_by(GeneratedDocument.created_at.desc())
            .limit(30)
        )
    ]


@router.get("/generated-documents/{document_id}")
def read_document(document_id: uuid.UUID, ctx: CurrentAuth, db: ScopedDb) -> GeneratedDocumentOut:
    doc = db.get(GeneratedDocument, document_id)
    if doc is None:
        raise ApiError(404, "not_found", "Document introuvable.")
    return document_out(db, doc, ctx.user.can_see_prices)
