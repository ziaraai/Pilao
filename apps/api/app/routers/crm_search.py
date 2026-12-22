"""One search over the company's records (ADR-066)."""

from typing import Annotated

from fastapi import APIRouter, Depends, Query

from app.core.deps import CurrentAuth, ScopedDb, require_module
from app.schemas.crm_search import Search, SearchOut
from app.services import crm_search as svc

router = APIRouter(prefix="/crm", tags=["crm"], dependencies=[Depends(require_module("crm"))])


@router.get("/search")
def search(
    ctx: CurrentAuth,
    db: ScopedDb,
    q: Search = None,
    limit: Annotated[int, Query(ge=1, le=20)] = 5,
) -> SearchOut:
    """The records holding every word, ``limit`` of each kind at most."""
    return svc.search(db, ctx.org, ctx.user, q, limit)
