"""The step « À remplir » of a dossier (US-4.13, ADR-100)."""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends

from app.core.deps import CurrentAuth, ScopedDb, require_module
from app.core.errors import ApiError
from app.db.models import Bid
from app.schemas.to_fill import (
    ToFillAcceptIn,
    ToFillAnswerIn,
    ToFillChangeOut,
    ToFillKeepIn,
    ToFillOut,
)
from app.services import to_fill as svc
from app.services.to_fill_answers import Desk
from app.storage.objects import ObjectStorage, get_storage

router = APIRouter(tags=["to-fill"], dependencies=[Depends(require_module("reponse"))])
Storage = Annotated[ObjectStorage, Depends(get_storage)]


def _bid(db: ScopedDb, bid_id: uuid.UUID) -> Bid:
    bid = db.get(Bid, bid_id)
    if bid is None:
        raise ApiError(404, "not_found", "Dossier introuvable.")
    return bid


@router.get("/bids/{bid_id}/to-fill")
def read_table(bid_id: uuid.UUID, ctx: CurrentAuth, db: ScopedDb) -> ToFillOut:
    return svc.table(db, _bid(db, bid_id), ctx.user.can_see_prices)


def _changed(desk: Desk) -> ToFillChangeOut:
    table = svc.table(desk.db, desk.bid, desk.user.can_see_prices)
    return ToFillChangeOut(table=table, left=desk.left)


@router.post("/bids/{bid_id}/to-fill/answer")
def answer(
    bid_id: uuid.UUID, data: ToFillAnswerIn, ctx: CurrentAuth, db: ScopedDb, storage: Storage
) -> ToFillChangeOut:
    """An answer for this dossier, written where the memoir and the documents ask it."""
    desk = Desk(db, ctx.org, ctx.user, _bid(db, bid_id), storage)
    desk.say(data.key, data.answer)
    return _changed(desk)


@router.post("/bids/{bid_id}/to-fill/accept")
def accept(
    bid_id: uuid.UUID, data: ToFillAcceptIn, ctx: CurrentAuth, db: ScopedDb, storage: Storage
) -> ToFillChangeOut:
    """« J'accepte »: the promises of the memoir, or what the profile gives since."""
    desk = Desk(db, ctx.org, ctx.user, _bid(db, bid_id), storage)
    desk.accept(data.keys)
    return _changed(desk)


@router.post("/bids/{bid_id}/to-fill/keep")
def keep(
    bid_id: uuid.UUID, data: ToFillKeepIn, ctx: CurrentAuth, db: ScopedDb, storage: Storage
) -> ToFillChangeOut:
    """« Garder pour les prochains dossiers ? »"""
    desk = Desk(db, ctx.org, ctx.user, _bid(db, bid_id), storage)
    desk.keep(data.key, data.keep, data.agreed)
    return _changed(desk)
