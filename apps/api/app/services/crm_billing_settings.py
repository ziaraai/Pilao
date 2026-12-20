"""The billing settings of the CRM (ADR-060): one row per company, the defaults until the
first save; the numbering of the invoices."""

import uuid
from datetime import UTC, date, datetime

from sqlalchemy import func, inspect, select
from sqlalchemy.orm import Session

from app.core.errors import ApiError
from app.db.models import AuditLog, CrmInvoice, OrgBillingSettings, User
from app.db.models.crm_billing import DEFAULT_PENALTY
from app.domain.crm_billing import format_number, next_seq
from app.schemas.crm_billing import BillingSettingsIn, BillingSettingsOut
from app.services.documents import PARIS


def paris_today() -> date:
    return datetime.now(UTC).astimezone(PARIS).date()


def settings_row(db: Session, org_id: uuid.UUID) -> OrgBillingSettings:
    """The company's settings, or the defaults (not written) when it never saved any."""
    row = db.scalar(select(OrgBillingSettings).where(OrgBillingSettings.org_id == org_id))
    if row is not None:
        return row
    return OrgBillingSettings(
        org_id=org_id,
        payment_days=30,
        penalty_text=DEFAULT_PENALTY,
        vat_regime="normal",
        vat_on_debits=False,
        products_markup_bp=0,
        invoice_prefix="F",
    )


def last_seq(db: Session, org_id: uuid.UUID, series: str, year: int) -> int | None:
    return db.scalar(
        select(func.max(CrmInvoice.seq)).where(
            CrmInvoice.org_id == org_id, CrmInvoice.series == series, CrmInvoice.year == year
        )
    )


def _last_number(db: Session, org_id: uuid.UUID, year: int) -> str | None:
    return db.scalar(
        select(CrmInvoice.number)
        .where(
            CrmInvoice.org_id == org_id,
            CrmInvoice.series == "invoice",
            CrmInvoice.year == year,
            CrmInvoice.seq.is_not(None),
        )
        .order_by(CrmInvoice.seq.desc())
        .limit(1)
    )


def settings_out(db: Session, row: OrgBillingSettings, year: int) -> BillingSettingsOut:
    last = last_seq(db, row.org_id, "invoice", year)
    seq = next_seq(last, row.start_year, row.start_seq, year)
    return BillingSettingsOut(
        vat_number=row.vat_number,
        capital=row.capital,
        registry=row.trade_registry,
        iban=row.iban,
        bic=row.bic,
        payment_days=row.payment_days,
        penalty_text=row.penalty_text,
        vat_regime="franchise" if row.vat_regime == "franchise" else "normal",
        vat_on_debits=row.vat_on_debits,
        products_markup_bp=row.products_markup_bp,
        mediator=row.mediator,
        insurer=row.insurer,
        invoice_prefix=row.invoice_prefix,
        start_seq=row.start_seq if row.start_year == year else None,
        footer=row.footer,
        last_number=_last_number(db, row.org_id, year),
        next_number=format_number(row.invoice_prefix, year, seq),
    )


def get_settings(db: Session, user: User) -> BillingSettingsOut:
    return settings_out(db, settings_row(db, user.org_id), paris_today().year)


def save_settings(db: Session, user: User, data: BillingSettingsIn) -> BillingSettingsOut:
    year = paris_today().year
    row = settings_row(db, user.org_id)
    changed = data.start_seq is not None and not (
        data.start_seq == row.start_seq and row.start_year == year
    )
    if changed:
        last = last_seq(db, user.org_id, "invoice", year)
        if last is not None and data.start_seq is not None and data.start_seq <= last:
            number = _last_number(db, user.org_id, year)
            raise ApiError(
                422,
                "number_passed",
                f"La facture {number} est déjà émise : choisissez un numéro plus grand.",
            )
    fields = data.model_dump(exclude={"registry"})
    for key, value in fields.items():
        setattr(row, key, value)
    row.trade_registry = data.registry
    row.start_year = year if data.start_seq is not None else None
    if inspect(row).transient:
        db.add(row)
    db.flush()
    db.add(
        AuditLog(
            org_id=user.org_id,
            user_id=user.id,
            action="update",
            entity="crm_billing_settings",
            entity_id=row.id,
            meta={"invoice_prefix": row.invoice_prefix, "vat_regime": row.vat_regime},
        )
    )
    db.commit()
    return settings_out(db, row, year)
