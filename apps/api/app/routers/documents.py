import uuid
from typing import Annotated

from fastapi import APIRouter, Depends
from sqlalchemy import select

from app.core.deps import CurrentAuth, ScopedDb, require_module
from app.core.errors import ApiError
from app.db.models import Bid, File, GeneratedDocument, Memoir
from app.domain.form_lines import goes_to_profile, hint
from app.domain.missing import classify
from app.exports.dc_forms import FORMS
from app.exports.docx_builder import Line
from app.schemas.documents import (
    ChapterToComplete,
    DocumentAnswersIn,
    DocumentKindOut,
    DocumentLineOut,
    ExportCheckOut,
    ExportIn,
    GeneratedDocumentOut,
    MissingRequirement,
)
from app.services import document_answers, exports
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


def document_out(db: ScopedDb, doc: GeneratedDocument) -> GeneratedDocumentOut:
    record = db.get(File, doc.file_id) if doc.file_id else None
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
            [line_out(line) for line in document_answers.lines_of(doc)]
            if doc.kind in FORMS and doc.status == "ready"
            else []
        ),
    )


@router.get("/bids/{bid_id}/documents")
def list_documents(bid_id: uuid.UUID, db: ScopedDb) -> list[DocumentKindOut]:
    """US-4.5: the pre-filled documents of the bid, with the latest version of each."""
    latest = latest_documents(db, _bid(db, bid_id))
    return [
        DocumentKindOut(
            kind=kind,
            label=label,
            description=DESCRIPTIONS[kind],
            latest=document_out(db, latest[kind]) if kind in latest else None,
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
    return list_documents(bid_id, db)


@router.post("/bids/{bid_id}/documents/{kind}", status_code=201)
def generate_document(
    bid_id: uuid.UUID, kind: str, ctx: CurrentAuth, db: ScopedDb, storage: Storage
) -> GeneratedDocumentOut:
    """Build the document now from the profile and the analysed DCE (a few milliseconds)."""
    doc = svc.generate_form(db, ctx.org, ctx.user, _bid(db, bid_id), kind, storage)
    return document_out(db, doc)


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
    return document_out(db, doc)


@router.get("/memoirs/{memoir_id}/exports")
def list_exports(memoir_id: uuid.UUID, db: ScopedDb) -> list[GeneratedDocumentOut]:
    memoir = _memoir(db, memoir_id)
    return [
        document_out(db, d)
        for d in db.scalars(
            select(GeneratedDocument)
            .where(GeneratedDocument.memoir_id == memoir.id)
            .order_by(GeneratedDocument.created_at.desc())
            .limit(30)
        )
    ]


@router.get("/generated-documents/{document_id}")
def read_document(document_id: uuid.UUID, db: ScopedDb) -> GeneratedDocumentOut:
    doc = db.get(GeneratedDocument, document_id)
    if doc is None:
        raise ApiError(404, "not_found", "Document introuvable.")
    return document_out(db, doc)
