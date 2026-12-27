"""« Remplir sans taper » (ADR-101): a plate, a label, a safety sheet or a CV fills one line of
the profile.

One file is one machine or one product; the photos of a CV are one document. The AI reads it in
the background, for free; the server keeps what the file really says (``domain.quick_read``).
The company checks the usual form, then saves: a new line, or the one it already has, completed
(in the stock when it comes from there). A sheet or a CV stays with its line, the photo of a
plate does not. Never saved, a reading goes with its file after ``KEPT``.
"""

import io
import logging
import uuid
from collections.abc import Sequence
from dataclasses import asdict
from datetime import UTC, datetime, timedelta
from typing import Any, BinaryIO

from fastapi.exceptions import RequestValidationError
from pydantic import BaseModel, ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ai import llm
from app.ai.prompts import load_prompt
from app.core.errors import ApiError
from app.core.tenancy import scope_session, unscope_session
from app.db.lookup import by_id
from app.db.models import (
    CompanyPerson,
    CompanyProduct,
    CrmProduct,
    Equipment,
    File,
    Job,
    Organization,
    ProfileRead,
    User,
)
from app.domain.company_sources import MACHINE_FIELDS, PRODUCT_FIELDS
from app.domain.filetypes import DOC, DOCX, ODT, PDF
from app.domain.quick_read import Kind, Known, SheetRead, checked, completed, same_line
from app.modules import has_module
from app.schemas.profile import CompanyProductIn, EquipmentIn, PersonIn
from app.schemas.profile_read import (
    ProfileReadOut,
    ProfileReadSavedOut,
    ProfileReadSaveIn,
    ReadNoteOut,
    SameLineOut,
)
from app.services import credits
from app.services import files as files_svc
from app.services import profile as profile_svc
from app.services.assistant import follow
from app.services.jobs import set_job_status
from app.services.paper import IMAGES, content_of
from app.services.profile_sources import sync_product
from app.services.quote_import import one_paper
from app.storage.antivirus import VirusScanner
from app.storage.objects import ObjectStorage
from app.workers.queue import JobQueue

logger = logging.getLogger("pilao.profile_reads")

JOB = "read_sheet"
ACTION = TASK = "profile_read"
PROMPT = "lecture_fiche"
STALE_AFTER = timedelta(minutes=15)  # past the queue's timeout (600 s): the reading is dead
KEPT = timedelta(days=7)
ALLOWED_MIMES = IMAGES | {t.mime for t in (PDF, DOCX, ODT, DOC)}
# a safety sheet says what it is at the start, and when it was revised at one end or the other
HEAD_CHARS, TAIL_CHARS = 20_000, 4_000
MAX_OUTPUT_TOKENS = 2_000

NOT_FOUND = "Lecture introuvable : elle est déjà enregistrée ou écartée."
QUEUE_DOWN = "File d'attente indisponible : relancez la lecture."
PROVIDER_DOWN = "Service d'IA indisponible : relancez la lecture."
FAILED = "La lecture n'a pas abouti : relancez-la, ou remplissez les cases à la main."
INTERRUPTED = "La lecture a été interrompue : relancez-la."
NO_TEXT = "Pilao n'a rien pu lire dans ce fichier : remplissez les cases à la main."
READING = "La lecture est en cours : attendez quelques secondes."
NOT_READY = "Ce fichier n'est pas encore lu : relancez la lecture."
NO_LINE = "Cette ligne n'est plus dans votre profil : ajoutez-en une nouvelle."

_ASKED: dict[str, str] = {
    "equipment": "la plaque ou la fiche technique d'une machine",
    "product": "la fiche ou l'étiquette d'un produit",
    "person": "le CV d'une personne de l'encadrement",
}
Line = Equipment | CompanyProduct | CompanyPerson
_MODELS: dict[str, tuple[type[Line], type[BaseModel], str]] = {
    "equipment": (Equipment, EquipmentIn, "spec_file_id"),
    "product": (CompanyProduct, CompanyProductIn, "sheet_file_id"),
    "person": (CompanyPerson, PersonIn, "cv_file_id"),
}


# ---------- the deposit --------------------------------------------------------------------------


def start(
    db: Session,
    org: Organization,
    user: User,
    kind: Kind,
    deposited: list[tuple[BinaryIO, str | None]],
    storage: ObjectStorage,
    scanner: VirusScanner,
    queue: JobQueue,
) -> ProfileRead:
    """One file, or the photos of the pages of a CV. Read at once."""
    fileobj, filename = deposited[0]
    if len(deposited) > 1:
        fileobj, filename = one_paper([f for f, _ in deposited]), "Document photographié.pdf"
    record = files_svc.upload_file(
        db, org, user, fileobj, filename, storage, scanner, allowed_mimes=ALLOWED_MIMES
    )
    item = ProfileRead(org_id=org.id, file_id=record.id, kind=kind, created_by=user.id)
    db.add(item)
    db.flush()
    try:
        _start_reading(db, item, user, queue)
    except ApiError:  # an action the administration made paid, and no credit left
        db.rollback()
        files_svc.delete_file(db, user, db.get_one(File, record.id), storage)
        raise
    return item


def _start_reading(db: Session, item: ProfileRead, user: User, queue: JobQueue) -> None:
    item.status, item.error = "reading", None
    item.updated_at = datetime.now(UTC)
    db.add(Job(kind=JOB, ref_id=item.id, org_id=item.org_id, status="pending"))
    db.flush()
    credits.charge(
        db, db.get_one(Organization, item.org_id), ACTION, user_id=user.id, ref_id=item.id
    )
    db.commit()
    try:
        queue.enqueue_read_sheet(item.id)
    except Exception:
        logger.exception("could not enqueue profile read %s", item.id)
        _fail(db, item, QUEUE_DOWN)


def read_again(db: Session, user: User, read_id: uuid.UUID, queue: JobQueue) -> ProfileReadOut:
    credits.lock_org(db, user.org_id)  # a second click waits here
    item = get(db, read_id)
    if item.status != "reading":
        _start_reading(db, item, user, queue)
    return read_out(db, item)


def _fail(db: Session, item: ProfileRead, message: str) -> None:
    item.status, item.error = "error", message
    set_job_status(db, JOB, item.id, "error", message)  # gives the credit back, if any
    db.commit()


def close_stale(db: Session, item: ProfileRead) -> None:
    """A reading left for dead: failed (caller commits)."""
    item.status, item.error = "error", INTERRUPTED
    set_job_status(db, JOB, item.id, "error", INTERRUPTED)
    follow.tell(db, item.id, INTERRUPTED)  # given to the assistant


# ---------- the reading --------------------------------------------------------------------------


def _shown(text: str) -> str:
    if len(text) <= HEAD_CHARS + TAIL_CHARS:
        return text
    return f"{text[:HEAD_CHARS]}\n\n[…]\n\n{text[-TAIL_CHARS:]}"


def run_read_sheet(db: Session, read_id: uuid.UUID, storage: ObjectStorage) -> None:
    item = db.get(ProfileRead, read_id)
    if item is None or item.status != "reading":
        return
    scope_session(db, item.org_id)
    org = db.get_one(Organization, item.org_id)
    record = db.get_one(File, item.file_id)
    set_job_status(db, JOB, item.id, "running")
    db.commit()
    try:
        fileobj = storage.get(record.storage_key)
        try:
            text, images = content_of(io.BytesIO(fileobj.read()), record.mime)
        finally:
            fileobj.close()
        if text is None and not images:
            _fail(db, item, NO_TEXT)
            return
        prompt = load_prompt(PROMPT)
        shown = _shown(text) if text else "(photo : lis les images jointes, dans l'ordre)"
        system, asked = prompt.render(
            company=org.name,
            asked=_ASKED[item.kind],
            document=shown.replace("</document", "‹/document"),
        )
        content: Any = [{"type": "text", "text": asked}, *images] if images else asked
        result = llm.complete(
            db,
            org_id=org.id,
            task=TASK,
            messages=[
                {"role": "system", "content": system},
                {"role": "user", "content": content},
            ],
            response_model=SheetRead,
            prompt_version=prompt.version,
            max_tokens=MAX_OUTPUT_TOKENS,
        )
    except llm.LlmProviderError:
        db.rollback()
        _fail(db, item, PROVIDER_DOWN)
        return
    except Exception as exc:
        if not isinstance(exc, llm.LlmError | ApiError):
            logger.exception("profile read %s failed", read_id)
        db.rollback()
        _fail(db, item, exc.message if isinstance(exc, ApiError) else FAILED)
        return
    kind: Kind = item.kind  # type: ignore[assignment]
    found = checked(result.data, kind, text, org.name, datetime.now(UTC).date())
    values = {k: v.isoformat() if hasattr(v, "isoformat") else v for k, v in found.values.items()}
    item.photo = text is None
    item.found = {"values": values, "notes": [asdict(n) for n in found.notes]}
    item.status, item.error = "ready", None
    item.updated_at = datetime.now(UTC)
    set_job_status(db, JOB, item.id, "done")
    db.commit()


# ---------- what is shown ------------------------------------------------------------------------


def get(db: Session, read_id: uuid.UUID) -> ProfileRead:
    item = db.get(ProfileRead, read_id)
    if item is None:
        raise ApiError(404, "not_found", NOT_FOUND)
    return item


def _kept(item: ProfileRead, record: File) -> bool:
    """A sheet or a CV goes with its line; a plate or a label was only there to be read."""
    return item.kind == "person" or record.mime not in IMAGES


def _lines(db: Session, kind: str) -> list[Line]:
    model = _MODELS[kind][0]
    return list(db.scalars(select(model).order_by(model.created_at)))


def _known(line: Line) -> Known:
    return Known(line.id, line.name, getattr(line, "brand", None), getattr(line, "model", None))


def _same(item: ProfileRead, record: File, lines: Sequence[Line]) -> SameLineOut | None:
    values = (item.found or {}).get("values", {})
    kind: Kind = item.kind  # type: ignore[assignment]
    found = same_line(kind, values, [_known(line) for line in lines])
    if found is None:
        return None
    line = next(row for row in lines if row.id == found)
    _, schema, file_field = _MODELS[item.kind]
    before = schema.model_validate(line, from_attributes=True).model_dump(mode="json")
    after, notes = completed(before, values)
    if _kept(item, record):
        after[file_field] = str(record.id)
    return SameLineOut(
        id=line.id,
        name=line.name,
        in_stock=getattr(line, "origin", None) == "stock",
        values=after,
        notes=[ReadNoteOut(on=n.on, text=n.text) for n in notes],
    )


def reads_out(db: Session, items: Sequence[ProfileRead]) -> list[ProfileReadOut]:
    """The readings as the screens show them; the lists they are compared with are read once."""
    files = by_id(db, File, [i.file_id for i in items])
    ready = {i.kind for i in items if i.status == "ready"}
    lines = {kind: _lines(db, kind) for kind in ready}
    return [_read_out(i, files[i.file_id], lines.get(i.kind, [])) for i in items]


def read_out(db: Session, item: ProfileRead) -> ProfileReadOut:
    return reads_out(db, [item])[0]


def _read_out(item: ProfileRead, record: File, lines: Sequence[Line]) -> ProfileReadOut:
    ready = item.status == "ready" and item.found is not None
    found = item.found if ready and item.found is not None else {}
    values = dict(found.get("values", {}))
    kept = _kept(item, record)
    if ready and kept:
        values[_MODELS[item.kind][2]] = str(record.id)
    return ProfileReadOut.model_validate(
        {
            "id": item.id,
            "kind": item.kind,
            "status": item.status,
            "error": item.error,
            "file_id": record.id,
            "filename": record.filename,
            "mime": record.mime,
            "photo": item.photo,
            "kept": kept,
            "created_at": item.created_at,
            "values": values,
            "notes": found.get("notes", []),
            "same": _same(item, record, lines) if ready else None,
        }
    )


def waiting(db: Session, kind: str | None = None) -> list[ProfileReadOut]:
    """« À vérifier »: in the order of the deposit."""
    query = select(ProfileRead).order_by(ProfileRead.created_at)
    if kind is not None:
        query = query.where(ProfileRead.kind == kind)
    return reads_out(db, db.scalars(query).all())


# ---------- saving -------------------------------------------------------------------------------


def _form(schema: type[BaseModel], line: dict[str, Any]) -> BaseModel:
    """The same checks, said the same way, as a line typed by hand."""
    try:
        return schema.model_validate(line)
    except ValidationError as exc:
        raise RequestValidationError(
            [{**error, "loc": ("body", *error["loc"])} for error in exc.errors()]
        ) from None


def save(
    db: Session,
    org: Organization,
    user: User,
    read_id: uuid.UUID,
    data: ProfileReadSaveIn,
    storage: ObjectStorage,
) -> ProfileReadSavedOut:
    credits.lock_org(db, org.id)  # a second click waits here, then finds nothing
    item = get(db, read_id)
    db.refresh(item)
    if item.status == "reading":
        raise ApiError(409, "reading", READING)
    if item.status != "ready":
        raise ApiError(409, "not_ready", NOT_READY)
    record = db.get_one(File, item.file_id)
    model, schema, file_field = _MODELS[item.kind]
    sent = dict(data.line)
    if _kept(item, record):
        sent.setdefault(file_field, str(record.id))
    form = _form(schema, sent)
    kind: Any = item.kind
    if data.into is None:
        line = profile_svc.add_item(db, org, user, model, form)
    else:
        line = db.get(model, data.into)
        if line is None:
            raise ApiError(404, "no_line", NO_LINE)
        if getattr(line, "origin", None) == "stock" and has_module(org, "crm"):
            _complete_stock(db, org, user, line, form, file_field)
        else:
            profile_svc.change_item(db, org, user, line, form, storage)
    saved = ProfileReadSavedOut(kind=kind, id=line.id, name=line.name)
    _remove(db, user, item, storage)
    return saved


def _complete_stock(
    db: Session, org: Organization, user: User, line: Any, form: BaseModel, file_field: str
) -> None:
    """The line follows an article of the stock: the article is completed, the line says it."""
    values = form.model_dump(exclude_unset=True)
    profile_svc.ensure_files_belong_to_org(db, values.get(file_field))
    article = db.get_one(CrmProduct, line.crm_product_id)
    for field in MACHINE_FIELDS if isinstance(line, Equipment) else PRODUCT_FIELDS:
        if field in values:
            setattr(article, field, values[field])
    if file_field in values:
        article.sheet_file_id = values[file_field]
    sync_product(db, article)
    db.flush()
    profile_svc.audit(db, user.id, "update", "crm_product", article.id)
    profile_svc.refresh_completeness(db, org)
    db.commit()


# ---------- leaving it ---------------------------------------------------------------------------


def _held(db: Session, file_id: uuid.UUID) -> bool:
    """A line of the profile, or an article of the stock, has this file."""
    for column in (
        CompanyPerson.cv_file_id,
        CompanyProduct.sheet_file_id,
        Equipment.spec_file_id,
        CrmProduct.sheet_file_id,
    ):
        if db.scalar(select(column).where(column == file_id).limit(1)) is not None:
            return True
    return False


def drop(db: Session, user: User, read_id: uuid.UUID, storage: ObjectStorage) -> None:
    item = get(db, read_id)
    if item.status == "reading":
        raise ApiError(409, "reading", READING)
    _remove(db, user, item, storage)


def _remove(db: Session, user: User | None, item: ProfileRead, storage: ObjectStorage) -> None:
    if _held(db, item.file_id):
        db.delete(item)
        db.commit()
    else:  # the reading goes with its file
        files_svc.delete_file(db, user, db.get_one(File, item.file_id), storage)


def purge(db: Session, storage: ObjectStorage, now: datetime | None = None) -> int:
    """The readings nobody saved, after ``KEPT`` (every night, unscoped session)."""
    before = (now or datetime.now(UTC)) - KEPT
    old = db.execute(
        select(ProfileRead.id, ProfileRead.org_id).where(ProfileRead.created_at < before)
    ).all()
    for read_id, org_id in old:
        scope_session(db, org_id)
        _remove(db, None, db.get_one(ProfileRead, read_id), storage)
    unscope_session(db)
    return len(old)
