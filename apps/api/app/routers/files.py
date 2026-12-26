import mimetypes
import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Path, Query, Response, UploadFile
from fastapi.responses import FileResponse, StreamingResponse
from sqlalchemy import any_, select
from sqlalchemy.orm import Session

from app.core import links
from app.core.config import get_settings
from app.core.deps import CurrentAuth, ScopedDb, prices_hidden
from app.core.errors import ApiError
from app.db.models import (
    CompanyReference,
    ComplianceDocument,
    DceFile,
    DceVersion,
    File,
    KnowledgeDocument,
    Quote,
    QuoteImport,
    QuoteLink,
    TenderDce,
    User,
)
from app.db.session import get_db
from app.domain.assistant import screen_for
from app.domain.filetypes import PDF
from app.exports.dce_library import package
from app.modules import has_module
from app.schemas.files import DownloadUrlOut, FileOut, FileRecordOut, FileViewOut
from app.services import dce_share, file_view
from app.services import files as svc
from app.services.admin import dce_pieces
from app.storage.antivirus import ScannerUnavailable, VirusScanner, get_scanner
from app.storage.objects import DiskStorage, InvalidLink, ObjectStorage, get_storage

router = APIRouter(prefix="/files", tags=["files"])
Storage = Annotated[ObjectStorage, Depends(get_storage)]
_PRIVATE = {"Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff"}


@router.get("/download", include_in_schema=False)
def download(
    storage: Storage,
    k: Annotated[str, Query(max_length=100)],
    e: Annotated[int, Query()],
    n: Annotated[str, Query(max_length=300)],
    s: Annotated[str, Query(max_length=100)],
    v: Annotated[bool, Query()] = False,
) -> FileResponse:
    """A link signed by ``DiskStorage`` (the S3 equivalent of a presigned URL): no session,
    the signature and its expiry are the authorization. Declared before ``/{file_id}``."""
    if not isinstance(storage, DiskStorage):
        raise ApiError(404, "not_found", "Lien inconnu.")
    try:
        path = storage.open_signed(k, e, n, s, v)
    except InvalidLink as exc:
        raise ApiError(410, "link_invalid", "Lien expiré : relancez le téléchargement.") from exc
    except FileNotFoundError as exc:
        raise ApiError(404, "not_found", "Fichier introuvable.") from exc
    mime = mimetypes.guess_type(n)[0] or "application/octet-stream"
    return FileResponse(
        path,
        filename=n,  # with the UTF-8 name (filename*)
        content_disposition_type="inline" if v and mime in file_view.VIEWED else "attachment",
        media_type=mime,
        headers=_PRIVATE,
    )


@router.get("/dce/{line_id}", include_in_schema=False)
def download_dce(
    line_id: uuid.UUID,
    db: Annotated[Session, Depends(get_db)],
    storage: Storage,
    e: Annotated[int, Query()],
    s: Annotated[str, Query(max_length=100)],
) -> StreamingResponse:
    """A DCE of « Tous les DCE », its files in one ZIP made while it is sent (ADR-067). As above:
    the signature is the authorization (``dce_share.download_url`` gives it)."""
    if not links.valid(dce_share.LINK, str(line_id), e, s):
        raise ApiError(410, "link_invalid", "Lien expiré : relancez le téléchargement.")
    files = dce_pieces.entries(dce_pieces.received(db, db.get(TenderDce, line_id)))
    if not files:
        raise ApiError(404, "not_found", "Ce DCE n'est plus disponible.")
    db.commit()  # no transaction held while the ZIP goes out
    return StreamingResponse(
        package(files, storage),
        media_type="application/zip",
        headers={
            "Content-Disposition": f'attachment; filename="{dce_pieces.WHOLE}"',
            "Cache-Control": "private, no-store",
            "X-Content-Type-Options": "nosniff",
        },
    )


def _scanner() -> VirusScanner:
    try:
        return get_scanner()
    except ScannerUnavailable:  # production without ClamAV configured: fail closed
        raise svc.scan_unavailable() from None


def _get(db: ScopedDb, user: User, file_id: uuid.UUID) -> File:
    record = db.get(File, file_id)
    if record is None:
        raise ApiError(404, "not_found", "Fichier introuvable.")
    if not user.can_see_prices and record.id in svc.price_file_ids(db):
        raise prices_hidden()
    return record


@router.post("", status_code=201)
def upload(
    file: UploadFile,
    ctx: CurrentAuth,
    db: ScopedDb,
    storage: Storage,
    scanner: Annotated[VirusScanner, Depends(_scanner)],
) -> FileOut:
    record = svc.upload_file(db, ctx.org, ctx.user, file.file, file.filename, storage, scanner)
    return FileOut.model_validate(record)


@router.get("")
def list_files(
    ctx: CurrentAuth,
    db: ScopedDb,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> list[FileOut]:
    query = select(File).order_by(File.created_at.desc()).limit(limit).offset(offset)
    if not ctx.user.can_see_prices:
        query = query.where(File.id.not_in(svc.price_file_ids(db)))
    rows = db.scalars(query)
    return [FileOut.model_validate(r) for r in rows]


@router.get("/{file_id}")
def get_file(file_id: uuid.UUID, ctx: CurrentAuth, db: ScopedDb) -> FileOut:
    return FileOut.model_validate(_get(db, ctx.user, file_id))


@router.get("/{file_id}/download-url")
def download_url(
    file_id: uuid.UUID, ctx: CurrentAuth, db: ScopedDb, storage: Storage
) -> DownloadUrlOut:
    """Short-lived signed URL: the API never streams the file itself."""
    record = _get(db, ctx.user, file_id)
    ttl = get_settings().signed_url_ttl_seconds
    return DownloadUrlOut(
        url=storage.signed_download_url(record.storage_key, record.filename, ttl), expires_in=ttl
    )


@router.get("/{file_id}/view")
def view_file(file_id: uuid.UUID, ctx: CurrentAuth, db: ScopedDb, storage: Storage) -> FileViewOut:
    """How it opens on the screen: its pages, its sheets, the picture, or the text read in it."""
    out = file_view.view(db, _get(db, ctx.user, file_id), storage)
    owner = svc.record_of(db, file_id)
    if owner is not None and has_module(ctx.org, "reponse" if owner[0] == "bid" else "crm"):
        out.record = FileRecordOut.model_validate({"kind": owner[0], "href": screen_for(*owner)})
    return out


@router.get("/{file_id}/content", responses={200: {"content": {"application/pdf": {}}}})
def file_content(file_id: uuid.UUID, ctx: CurrentAuth, db: ScopedDb, storage: Storage) -> Response:
    """The PDF the reader shows (ADR-082): the file itself, in the pieces it asks for (Range), or
    the one made of a Word. The session is checked at each piece: no link that expires."""
    record = _get(db, ctx.user, file_id)
    db.expunge(record)
    db.commit()  # no transaction held while the file goes out
    if record.mime != PDF.mime:
        return Response(
            file_view.word_as_pdf(record, storage), media_type=PDF.mime, headers=_PRIVATE
        )
    if isinstance(storage, DiskStorage):
        return FileResponse(storage.path(record.storage_key), media_type=PDF.mime, headers=_PRIVATE)
    with storage.get(record.storage_key) as fileobj:
        return Response(fileobj.read(), media_type=PDF.mime, headers=_PRIVATE)


@router.get("/{file_id}/workbook", responses={200: {"content": {"application/json": {}}}})
def file_workbook(file_id: uuid.UUID, ctx: CurrentAuth, db: ScopedDb, storage: Storage) -> Response:
    """The sheets of a workbook, as the page draws them (``app/documents/workbook.py``)."""
    record = _get(db, ctx.user, file_id)
    db.expunge(record)
    db.commit()
    return Response(
        file_view.sheets(record, storage), media_type="application/json", headers=_PRIVATE
    )


@router.get("/{file_id}/pages/{page}", responses={200: {"content": {"image/webp": {}}}})
def file_page(
    file_id: uuid.UUID,
    page: Annotated[int, Path(ge=1, le=100_000)],
    ctx: CurrentAuth,
    db: ScopedDb,
    storage: Storage,
) -> Response:
    """One page of a PDF as a picture."""
    record = _get(db, ctx.user, file_id)
    db.expunge(record)
    db.commit()  # no transaction held while the page is drawn
    return Response(
        file_view.page(record, page, storage),
        media_type="image/webp",
        headers=_PRIVATE,
    )


@router.delete("/{file_id}", status_code=204)
def delete(file_id: uuid.UUID, ctx: CurrentAuth, db: ScopedDb, storage: Storage) -> Response:
    record = _get(db, ctx.user, file_id)
    # A file that backs an indexed document or an attestation must be deleted through its
    # owner, which also removes the derived data (search index...). Never leave orphans.
    for owner in (KnowledgeDocument, ComplianceDocument, DceFile):
        if db.scalar(select(owner.id).where(owner.file_id == record.id)) is not None:
            raise ApiError(
                409,
                "file_in_use",
                "Ce fichier est utilisé par un document : supprimez le document lui-même.",
            )
    deposited = select(DceVersion.id).where(any_(DceVersion.source_file_ids) == record.id)
    if db.scalar(deposited.limit(1)) is not None:
        raise ApiError(
            409, "file_in_use", "Ce fichier fait partie d'un DCE : supprimez le dossier lui-même."
        )
    original = select(Quote.id).where(Quote.source_file_id == record.id)
    waiting = select(QuoteImport.id).where(QuoteImport.file_id == record.id)
    if db.scalar(original.limit(1)) is not None or db.scalar(waiting.limit(1)) is not None:
        raise ApiError(
            409,
            "file_in_use",
            "Ce fichier est l'original d'un devis : supprimez le devis lui-même.",
        )
    signed = select(QuoteLink.id).where(QuoteLink.signed_file_id == record.id)
    if db.scalar(signed.limit(1)) is not None:
        raise ApiError(
            409,
            "file_in_use",
            "Ce fichier est le devis signé par le client : il reste avec son devis.",
        )
    # Reference photos are plain id lists (no foreign key): refuse rather than leave a dangling id.
    photo_of = select(CompanyReference.id).where(any_(CompanyReference.photo_file_ids) == record.id)
    if db.scalar(photo_of.limit(1)) is not None:
        raise ApiError(
            409,
            "file_in_use",
            "Ce fichier est une photo d'une référence : retirez-la de la référence d'abord.",
        )
    svc.delete_file(db, ctx.user, record, storage)
    return Response(status_code=204)
