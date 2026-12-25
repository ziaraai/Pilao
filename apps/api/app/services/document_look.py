"""How a company's quotes, invoices, credit notes and orders look (ADR-090): its template, its
colour, its logo; and what a quote says about it."""

from typing import Any

from sqlalchemy.orm import Session

from app.db.models import Organization, OrgBillingSettings
from app.exports.commercial_docx import TEMPLATES, Look, Template
from app.services.crm_invoices import seller_of
from app.services.documents import load_logo
from app.storage.objects import ObjectStorage


def template_of(value: str) -> Template:
    return next((t for t in TEMPLATES if t == value), "classique")


def look_of(
    db: Session, org: Organization, row: OrgBillingSettings, storage: ObjectStorage
) -> Look:
    return Look(
        template=template_of(row.doc_template),
        color=org.brand_color,
        logo=load_logo(db, org, storage),
        line_numbers=row.doc_line_numbers,
        section_totals=row.doc_section_totals,
    )


def quote_seller(org: Organization, row: OrgBillingSettings) -> dict[str, Any]:
    """The company as its quotes show it, today (an issued invoice has its own frozen copy)."""
    return {
        **seller_of(org),
        "capital": row.capital,
        "registry": row.trade_registry,
        "vat_number": row.vat_number,
        "iban": row.iban,
        "bic": row.bic,
        "insurer": row.insurer,
        "signatory_name": org.signatory_name,
        "signatory_role": org.signatory_role,
    }
