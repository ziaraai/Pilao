"""Estimated hours (ADR-062): « Mes cadences » and the surfaces of a dossier."""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends

from app.core.deps import PRICES, CurrentAuth, ScopedDb, require_module
from app.core.errors import ApiError
from app.db.models import Bid
from app.schemas.pricing import PricesOut
from app.schemas.surfaces import CadenceOut, CadencesIn, ZonesIn
from app.services import pricing
from app.services import surface_estimates as estimates
from app.services import surfaces as svc
from app.workers.queue import JobQueue, get_job_queue

router = APIRouter(tags=["surfaces"], dependencies=[Depends(require_module("reponse"))])
Queue = Annotated[JobQueue, Depends(get_job_queue)]


def _bid(db: ScopedDb, bid_id: uuid.UUID) -> Bid:
    bid = db.get(Bid, bid_id)
    if bid is None:
        raise ApiError(404, "not_found", "Dossier introuvable.")
    return bid


@router.get("/profile/cadences")
def get_cadences(ctx: CurrentAuth, db: ScopedDb) -> list[CadenceOut]:
    return estimates.cadences_out(db, ctx.org.id)


@router.put("/profile/cadences")
def put_cadences(data: CadencesIn, ctx: CurrentAuth, db: ScopedDb) -> list[CadenceOut]:
    return estimates.save_cadences(db, ctx.user, ctx.org.id, data)


@router.post("/profile/cadences")
def post_cadences(data: CadencesIn, ctx: CurrentAuth, db: ScopedDb) -> list[CadenceOut]:
    """The cadences missing in a dossier, added without touching the others."""
    return estimates.add_cadences(db, ctx.user, ctx.org.id, data)


@router.post("/bids/{bid_id}/surfaces/read", status_code=202, dependencies=[PRICES])
def read_surfaces(bid_id: uuid.UUID, ctx: CurrentAuth, db: ScopedDb, queue: Queue) -> PricesOut:
    """« Lire les surfaces » (paid): the zones to clean, read in the DCE in the background."""
    bid = _bid(db, bid_id)
    svc.start_read(db, ctx.user, bid, queue)
    return pricing.prices_for_bid(db, bid)


@router.put("/bids/{bid_id}/surfaces", dependencies=[PRICES])
def put_surfaces(bid_id: uuid.UUID, data: ZonesIn, ctx: CurrentAuth, db: ScopedDb) -> PricesOut:
    """The table of the zones, corrected by the company (free)."""
    bid = _bid(db, bid_id)
    svc.update_zones(db, ctx.user, bid, data)
    return pricing.prices_for_bid(db, bid)


@router.post("/bids/{bid_id}/surfaces/apply", dependencies=[PRICES])
def take_hours(bid_id: uuid.UUID, ctx: CurrentAuth, db: ScopedDb) -> PricesOut:
    """« Reprendre toutes les heures »: the proposals into the empty lines."""
    bid = _bid(db, bid_id)
    svc.take_all_hours(db, ctx.user, bid)
    return pricing.prices_for_bid(db, bid)
