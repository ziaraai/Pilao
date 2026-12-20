"""CRM invoices (ADR-060): the billing settings, the invoices and credit notes, their file,
their payments and reminders."""

from fastapi import APIRouter, Depends

from app.core.deps import CurrentAuth, ScopedDb, require_module
from app.schemas.crm_billing import BillingSettingsIn, BillingSettingsOut
from app.services import crm_billing_settings as settings_svc

router = APIRouter(prefix="/crm", tags=["crm"], dependencies=[Depends(require_module("crm"))])


@router.get("/billing-settings")
def get_billing_settings(ctx: CurrentAuth, db: ScopedDb) -> BillingSettingsOut:
    return settings_svc.get_settings(db, ctx.user)


@router.put("/billing-settings")
def put_billing_settings(
    data: BillingSettingsIn, ctx: CurrentAuth, db: ScopedDb
) -> BillingSettingsOut:
    return settings_svc.save_settings(db, ctx.user, data)
