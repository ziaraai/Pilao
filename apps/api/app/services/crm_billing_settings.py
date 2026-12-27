"""The billing settings of the CRM (ADR-060): one row per company, the defaults until the
first save. How the documents look and are numbered is in ``document_settings`` (ADR-090)."""

import uuid
from datetime import UTC, date, datetime

from sqlalchemy import inspect, select
from sqlalchemy.orm import Session

from app.db.models import AuditLog, OrgBillingSettings, User
from app.db.models.crm_billing import DEFAULT_PENALTY
from app.schemas.crm_billing import BillingSettingsIn, BillingSettingsOut
from app.services import numbers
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
        doc_template="classique",
        doc_line_numbers=True,
        doc_section_totals=True,
        number_year="yyyy",
        number_digits=4,
        number_separator="-",
        quote_prefix="D",
        invoice_prefix="F",
        credit_prefix="AV",
        order_prefix="BC",
        contract_prefix="C",
        quote_validity_days=30,
        quote_vat_bp=2000,
        quote_deposit_bp=0,
    )


def settings_out(db: Session, row: OrgBillingSettings, year: int) -> BillingSettingsOut:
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
        footer=row.footer,
        last_number=numbers.last_number(db, row, "invoice", year),
        next_number=numbers.upcoming(db, row, "invoice", year)[1],
    )


def get_settings(db: Session, user: User) -> BillingSettingsOut:
    return settings_out(db, settings_row(db, user.org_id), paris_today().year)


def save_identity(db: Session, user: User, change: dict[str, str]) -> None:
    """The capital and the registry, answered from a dossier (ADR-098); the caller commits."""
    row = settings_row(db, user.org_id)
    row.capital = change.get("capital", row.capital)
    row.trade_registry = change.get("registry", row.trade_registry)
    db.add(row)
    db.flush()
    db.add(
        AuditLog(
            org_id=user.org_id,
            user_id=user.id,
            action="update",
            entity="crm_billing_settings",
            entity_id=row.id,
            meta={"fields": sorted(change)},
        )
    )


def save_settings(db: Session, user: User, data: BillingSettingsIn) -> BillingSettingsOut:
    row = settings_row(db, user.org_id)
    fields = data.model_dump(exclude={"registry"})
    for key, value in fields.items():
        setattr(row, key, value)
    row.trade_registry = data.registry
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
            meta={"vat_regime": row.vat_regime},
        )
    )
    db.commit()
    return settings_out(db, row, paris_today().year)
