"""The CRM's figures of a year (ADR-060): on screen and in Excel."""

from typing import Annotated

from fastapi import APIRouter, Depends, Query, Response

from app.core.deps import CurrentAuth, ScopedDb, require_module
from app.schemas.crm_stats import StatsOut
from app.services import crm_stats as svc
from app.services.crm_billing_settings import paris_today
from app.services.crm_invoice_exports import XLSX_MIME

router = APIRouter(prefix="/crm", tags=["crm"], dependencies=[Depends(require_module("crm"))])

Year = Annotated[int | None, Query(ge=2000, le=2100)]


@router.get("/stats")
def get_stats(ctx: CurrentAuth, db: ScopedDb, year: Year = None) -> StatsOut:
    today = paris_today()
    return svc.build(db, ctx.org.id, year or today.year, today)


@router.get("/stats.xlsx")
def export_stats(ctx: CurrentAuth, db: ScopedDb, year: Year = None) -> Response:
    today = paris_today()
    stats = svc.build(db, ctx.org.id, year or today.year, today)
    name = f"statistiques-{stats.year}.xlsx"
    return Response(
        svc.xlsx(stats),
        media_type=XLSX_MIME,
        headers={"Content-Disposition": f'attachment; filename="{name}"'},
    )
