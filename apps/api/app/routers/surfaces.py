"""Estimated hours (ADR-062): « Mes cadences » and the surfaces of a dossier."""

from fastapi import APIRouter, Depends

from app.core.deps import CurrentAuth, ScopedDb, require_module
from app.schemas.surfaces import CadenceOut, CadencesIn
from app.services import surface_estimates as estimates

router = APIRouter(tags=["surfaces"], dependencies=[Depends(require_module("reponse"))])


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
