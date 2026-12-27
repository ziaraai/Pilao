"""« Faire remplir par quelqu'un » (US-4.14, ADR-101): the Word with yellow boxes of a dossier, and
the one of the profile."""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Response, UploadFile

from app.core.deps import CurrentAuth, ScopedDb, require_any_module, require_module
from app.core.errors import ApiError
from app.db.models import Bid
from app.documents.ask_form import MAX_BYTES
from app.schemas.ask_form import WordReadOut, WordSavedOut, WordSaveIn
from app.services import ask_form as svc
from app.storage.objects import ObjectStorage, get_storage

router = APIRouter(tags=["ask-form"])
Storage = Annotated[ObjectStorage, Depends(get_storage)]
DOCX = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
OF_BID = "/bids/{bid_id}/to-fill/word"
OF_PROFILE = "/profile/word"
Tenders = Depends(require_module("reponse"))
Anyone = Depends(require_any_module("reponse", "crm"))


def _bid(db: ScopedDb, bid_id: uuid.UUID) -> Bid:
    bid = db.get(Bid, bid_id)
    if bid is None:
        raise ApiError(404, "not_found", "Dossier introuvable.")
    return bid


def _word(content: bytes, name: str) -> Response:
    return Response(
        content,
        media_type=DOCX,
        headers={"Content-Disposition": f'attachment; filename="{name}"'},
    )


@router.get(OF_BID, dependencies=[Tenders])
def bid_word(bid_id: uuid.UUID, ctx: CurrentAuth, db: ScopedDb, storage: Storage) -> Response:
    """What this dossier still lacks, to be filled in Word by someone else."""
    return _word(svc.word_of_bid(db, _bid(db, bid_id), ctx.user, storage), "a-remplir-dossier.docx")


@router.post(OF_BID, dependencies=[Tenders])
def read_bid_word(
    bid_id: uuid.UUID, file: UploadFile, ctx: CurrentAuth, db: ScopedDb
) -> WordReadOut:
    """What the Word given back says; nothing is saved."""
    return svc.read_for_bid(db, _bid(db, bid_id), ctx.user, file.file.read(MAX_BYTES + 1))


@router.post(f"{OF_BID}/save", dependencies=[Tenders])
def save_bid_word(
    bid_id: uuid.UUID, data: WordSaveIn, ctx: CurrentAuth, db: ScopedDb, storage: Storage
) -> WordSavedOut:
    return svc.save_for_bid(db, ctx.org, ctx.user, _bid(db, bid_id), data, storage)


@router.get(OF_PROFILE, dependencies=[Anyone])
def profile_word(ctx: CurrentAuth, db: ScopedDb, storage: Storage) -> Response:
    return _word(svc.word_of_profile(db, ctx.org, ctx.user, storage), "a-remplir-profil.docx")


@router.post(OF_PROFILE, dependencies=[Anyone])
def read_profile_word(file: UploadFile, ctx: CurrentAuth, db: ScopedDb) -> WordReadOut:
    return svc.read_for_profile(db, ctx.org, ctx.user, file.file.read(MAX_BYTES + 1))


@router.post(f"{OF_PROFILE}/save", dependencies=[Anyone])
def save_profile_word(
    data: WordSaveIn, ctx: CurrentAuth, db: ScopedDb, storage: Storage
) -> WordSavedOut:
    return svc.save_for_profile(db, ctx.org, ctx.user, data, storage)
