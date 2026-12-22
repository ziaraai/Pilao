"""The CRM's figures of a year and the hours for the payroll (ADR-060): on screen and in Excel."""

from typing import Annotated

from fastapi import APIRouter, Depends, Query, Response

from app.core.deps import PRICES, CurrentAuth, ScopedDb, require_module
from app.schemas.crm_stats import PayrollOut, StatsOut
from app.services import crm_payroll
from app.services import crm_stats as svc
from app.services.crm_billing_settings import paris_today
from app.services.crm_invoice_exports import XLSX_MIME

router = APIRouter(prefix="/crm", tags=["crm"], dependencies=[Depends(require_module("crm"))])

Year = Annotated[int | None, Query(ge=2000, le=2100)]
Month = Annotated[str, Query(pattern=r"^20\d{2}-(0[1-9]|1[0-2])$")]


@router.get("/stats", dependencies=[PRICES])
def get_stats(ctx: CurrentAuth, db: ScopedDb, year: Year = None) -> StatsOut:
    today = paris_today()
    return svc.build(db, ctx.org.id, year or today.year, today)


@router.get("/stats.xlsx", dependencies=[PRICES])
def export_stats(ctx: CurrentAuth, db: ScopedDb, year: Year = None) -> Response:
    today = paris_today()
    stats = svc.build(db, ctx.org.id, year or today.year, today)
    name = f"statistiques-{stats.year}.xlsx"
    return Response(
        svc.xlsx(stats),
        media_type=XLSX_MIME,
        headers={"Content-Disposition": f'attachment; filename="{name}"'},
    )


@router.get("/payroll")
def get_payroll(ctx: CurrentAuth, db: ScopedDb, month: Month) -> PayrollOut:
    return crm_payroll.build(db, ctx.org.id, month)


@router.get("/payroll.xlsx")
def export_payroll(ctx: CurrentAuth, db: ScopedDb, month: Month) -> Response:
    payroll = crm_payroll.build(db, ctx.org.id, month)
    return Response(
        crm_payroll.xlsx(payroll),
        media_type=XLSX_MIME,
        headers={"Content-Disposition": f'attachment; filename="heures-{month}.xlsx"'},
    )
