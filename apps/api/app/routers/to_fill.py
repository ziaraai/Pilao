"""The step « À remplir » of a dossier (US-4.8, ADR-100)."""

import uuid

from fastapi import APIRouter, Depends

from app.core.deps import CurrentAuth, ScopedDb, require_module
from app.core.errors import ApiError
from app.db.models import Bid
from app.schemas.to_fill import ToFillOut
from app.services import to_fill as svc

router = APIRouter(tags=["to-fill"], dependencies=[Depends(require_module("reponse"))])


def _bid(db: ScopedDb, bid_id: uuid.UUID) -> Bid:
    bid = db.get(Bid, bid_id)
    if bid is None:
        raise ApiError(404, "not_found", "Dossier introuvable.")
    return bid


@router.get("/bids/{bid_id}/to-fill")
def read_table(bid_id: uuid.UUID, ctx: CurrentAuth, db: ScopedDb) -> ToFillOut:
    return svc.table(db, _bid(db, bid_id), ctx.user.can_see_prices)
