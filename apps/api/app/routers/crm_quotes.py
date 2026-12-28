"""CRM quotes: the list with its figures, a quote of the CRM, its copy, its stage, its files
(ADR-058, ADR-060)."""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Response, status

from app.core.deps import PRICES, CurrentAuth, ScopedDb, require_module
from app.core.email import Mailer, get_mailer
from app.schemas.crm import (
    CrmQuoteIn,
    CrmQuoteOut,
    CrmQuotesOut,
    QuoteCopyIn,
    QuoteFilter,
    StageIn,
)
from app.schemas.crm_billing import EmailDraftOut, InvoiceMailIn
from app.schemas.crm_search import From, Search, To
from app.schemas.files import DownloadUrlOut
from app.schemas.quote_page import QuoteLinkOut
from app.schemas.quotes import QuoteDownloadIn
from app.services import crm_quote_mail as mail_svc
from app.services import crm_quotes as svc
from app.services import quote_links, quotes
from app.storage.objects import ObjectStorage, get_storage
from app.workers.queue import JobQueue, get_job_queue

router = APIRouter(
    prefix="/crm", tags=["crm"], dependencies=[Depends(require_module("crm")), PRICES]
)

Storage = Annotated[ObjectStorage, Depends(get_storage)]
Queue = Annotated[JobQueue, Depends(get_job_queue)]


@router.get("/quotes")
def list_quotes(
    ctx: CurrentAuth,
    db: ScopedDb,
    stage: QuoteFilter | None = None,
    client_id: uuid.UUID | None = None,
    q: Search = None,
    start: From = None,
    end: To = None,
) -> CrmQuotesOut:
    return svc.list_quotes(
        db, ctx.org.id, stage=stage, client_id=client_id, q=q, start=start, end=end
    )


@router.post("/quotes", status_code=status.HTTP_201_CREATED)
def create_quote(data: CrmQuoteIn, ctx: CurrentAuth, db: ScopedDb, queue: Queue) -> CrmQuoteOut:
    return svc.create_quote(db, ctx.user, data, queue)


@router.get("/quotes/{quote_id}")
def get_quote(quote_id: uuid.UUID, _: CurrentAuth, db: ScopedDb) -> CrmQuoteOut:
    return svc.one_quote(db, quote_id)


@router.put("/quotes/{quote_id}")
def update_quote(
    quote_id: uuid.UUID, data: CrmQuoteIn, ctx: CurrentAuth, db: ScopedDb, queue: Queue
) -> CrmQuoteOut:
    return svc.update_quote(db, ctx.user, quote_id, data, queue)


@router.delete("/quotes/{quote_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_quote(quote_id: uuid.UUID, ctx: CurrentAuth, db: ScopedDb, storage: Storage) -> Response:
    svc.delete_quote(db, ctx.user, quote_id, storage)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/quotes/{quote_id}/copy", status_code=status.HTTP_201_CREATED)
def copy_quote(
    quote_id: uuid.UUID, data: QuoteCopyIn, ctx: CurrentAuth, db: ScopedDb, queue: Queue
) -> CrmQuoteOut:
    return svc.copy_quote(db, ctx.user, quote_id, data, queue)


@router.put("/quotes/{quote_id}/stage")
def set_stage(quote_id: uuid.UUID, data: StageIn, ctx: CurrentAuth, db: ScopedDb) -> CrmQuoteOut:
    return svc.set_stage(db, ctx.user, quote_id, data)


@router.get("/quotes/{quote_id}/email")
def quote_email(quote_id: uuid.UUID, _: CurrentAuth, db: ScopedDb) -> EmailDraftOut:
    """The e-mail proposed, to read and change before it is sent."""
    return mail_svc.one_draft(db, quote_id)


@router.post("/quotes/{quote_id}/send")
def send_quote(
    quote_id: uuid.UUID,
    data: InvoiceMailIn,
    ctx: CurrentAuth,
    db: ScopedDb,
    mailer: Annotated[Mailer, Depends(get_mailer)],
    storage: Storage,
) -> CrmQuoteOut:
    return mail_svc.send(db, ctx.user, quote_id, data, mailer, storage)


@router.post("/quotes/{quote_id}/link")
def share_quote(quote_id: uuid.UUID, ctx: CurrentAuth, db: ScopedDb) -> QuoteLinkOut:
    """The client's link, to give by SMS or WhatsApp (ADR-093): a draft is « envoyé »."""
    return quote_links.share(db, ctx.user, quote_id)


@router.post("/quotes/{quote_id}/seen", status_code=status.HTTP_204_NO_CONTENT)
def answer_seen(quote_id: uuid.UUID, _: CurrentAuth, db: ScopedDb) -> Response:
    quote_links.seen(db, quote_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/quotes/{quote_id}/questions/{question_id}/answered")
def question_answered(
    quote_id: uuid.UUID, question_id: uuid.UUID, ctx: CurrentAuth, db: ScopedDb
) -> CrmQuoteOut:
    quote_links.question_answered(db, ctx.user, quote_id, question_id)
    return svc.one_quote(db, quote_id)


@router.post("/quotes/{quote_id}/download")
def download_quote(
    quote_id: uuid.UUID, data: QuoteDownloadIn, _: CurrentAuth, db: ScopedDb, storage: Storage
) -> DownloadUrlOut:
    return quotes.download_file(db, svc.get_quote(db, quote_id), data.format, storage)
