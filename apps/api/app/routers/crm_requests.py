"""« Demandes » (ADR-095): the requests a company receives, and its answer."""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends

from app.core.config import get_settings
from app.core.deps import PRICES, CurrentAuth, ScopedDb, require_module
from app.routers.files import Storage
from app.schemas.files import DownloadUrlOut
from app.schemas.request_offers import (
    CompanyRequestOut,
    OfferIn,
    RequestListOut,
    RequestSettingsIn,
    RequestSettingsOut,
)
from app.services.paper import IMAGES
from app.services.requests import offers as svc
from app.workers.queue import JobQueue, get_job_queue

router = APIRouter(
    prefix="/crm/requests",
    tags=["crm"],
    dependencies=[Depends(require_module("crm")), Depends(require_module("demandes")), PRICES],
)
Queue = Annotated[JobQueue, Depends(get_job_queue)]


@router.get("")
def list_requests(_: CurrentAuth, db: ScopedDb) -> RequestListOut:
    return svc.all_of(db)


@router.get("/settings")
def read_settings(ctx: CurrentAuth, db: ScopedDb) -> RequestSettingsOut:
    return svc.settings_out(db, ctx.org)


@router.put("/settings")
def save_settings(data: RequestSettingsIn, ctx: CurrentAuth, db: ScopedDb) -> RequestSettingsOut:
    return svc.save_settings(db, ctx.org, data)


@router.get("/{offer_id}")
def get_request(offer_id: uuid.UUID, _: CurrentAuth, db: ScopedDb) -> CompanyRequestOut:
    return svc.one(db, offer_id)


@router.get("/{offer_id}/files/{file_id}")
def request_file(
    offer_id: uuid.UUID, file_id: uuid.UUID, _: CurrentAuth, db: ScopedDb, storage: Storage
) -> DownloadUrlOut:
    """A photo to look at, a document to download."""
    f = svc.file_of(db, offer_id, file_id)
    ttl = get_settings().signed_url_ttl_seconds
    if f.mime in IMAGES:
        url = storage.signed_view_url(f.storage_key, f.filename, f.mime, ttl)
    else:
        url = storage.signed_download_url(f.storage_key, f.filename, ttl)
    return DownloadUrlOut(url=url, expires_in=ttl)


@router.post("/{offer_id}/send")
def send_quote(
    offer_id: uuid.UUID, data: OfferIn, ctx: CurrentAuth, db: ScopedDb, queue: Queue
) -> CompanyRequestOut:
    """« Valider et envoyer »."""
    return svc.send(db, ctx.user, offer_id, data, queue)


@router.post("/{offer_id}/decline")
def decline(offer_id: uuid.UUID, ctx: CurrentAuth, db: ScopedDb, queue: Queue) -> CompanyRequestOut:
    """« Ne pas répondre »."""
    return svc.decline(db, ctx.user, offer_id, queue)
