"""The number the next quote, invoice, credit note or order takes (ADR-090), from the company's
settings. The caller holds the company's lock until it commits: two documents never read the
same last number."""

import uuid

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.db.models import CrmInvoice, CrmOrder, OrgBillingSettings, Quote
from app.domain.numbering import NumberFormat, Series, following


def format_of(row: OrgBillingSettings) -> NumberFormat:
    year = row.number_year
    return NumberFormat(
        year="yy" if year == "yy" else "none" if year == "none" else "yyyy",
        digits=row.number_digits,
        separator=row.number_separator,
    )


def _start(series: Series) -> str:
    """The invoices came first (ADR-060): their columns carry no name."""
    return "" if series == "invoice" else f"{series}_"


def prefix_of(row: OrgBillingSettings, series: Series) -> str:
    return str(getattr(row, f"{series}_prefix"))


def set_start(row: OrgBillingSettings, series: Series, year: int, seq: int) -> None:
    setattr(row, f"{_start(series)}start_year", year)
    setattr(row, f"{_start(series)}start_seq", seq)


def _asked(row: OrgBillingSettings, series: Series, year: int) -> int | None:
    """The first number asked for: this year's, or for good when the year is not written."""
    if format_of(row).yearly and getattr(row, f"{_start(series)}start_year") != year:
        return None
    seq: int | None = getattr(row, f"{_start(series)}start_seq")
    return seq


def last_of(db: Session, row: OrgBillingSettings, series: Series, year: int) -> int | None:
    """The highest counter given: this year's, or ever when the year is not written."""
    if series == "quote":
        asked = select(func.max(Quote.seq)).where(Quote.org_id == row.org_id)
        dated = asked.where(Quote.year == year)
    elif series == "order":
        asked = select(func.max(CrmOrder.seq)).where(CrmOrder.org_id == row.org_id)
        dated = asked.where(CrmOrder.year == year)
    else:
        asked = select(func.max(CrmInvoice.seq)).where(
            CrmInvoice.org_id == row.org_id, CrmInvoice.series == series
        )
        dated = asked.where(CrmInvoice.year == year)
    return db.scalar(dated if format_of(row).yearly else asked)


def _taken(db: Session, org_id: uuid.UUID, series: Series, number: str) -> bool:
    if series == "quote":
        said = number.lower()
        found = select(Quote.id).where(
            Quote.org_id == org_id,
            or_(func.lower(Quote.base_number) == said, func.lower(Quote.custom_number) == said),
        )
    elif series == "order":
        found = select(CrmOrder.id).where(CrmOrder.org_id == org_id, CrmOrder.number == number)
    else:  # an invoice and a credit note never share a number either
        found = select(CrmInvoice.id).where(
            CrmInvoice.org_id == org_id, CrmInvoice.number == number
        )
    return db.scalar(found.limit(1)) is not None


def upcoming(db: Session, row: OrgBillingSettings, series: Series, year: int) -> tuple[int, str]:
    """(counter, number) of the next document of the series, jumping over a number already
    there (typed by hand, or left by other settings)."""
    form, prefix = format_of(row), prefix_of(row, series)
    seq = following(last_of(db, row, series, year), _asked(row, series, year))
    while _taken(db, row.org_id, series, form.write(prefix, year, seq)):
        seq += 1
    return seq, form.write(prefix, year, seq)


def last_number(db: Session, row: OrgBillingSettings, series: Series, year: int) -> str | None:
    """The number of the last document of the series, as it was written."""
    if series == "quote":
        found = select(Quote.base_number).where(Quote.org_id == row.org_id, Quote.seq.is_not(None))
        order, dated = Quote.seq.desc(), Quote.year == year
    elif series == "order":
        found = select(CrmOrder.number).where(
            CrmOrder.org_id == row.org_id, CrmOrder.seq.is_not(None)
        )
        order, dated = CrmOrder.seq.desc(), CrmOrder.year == year
    else:
        found = select(CrmInvoice.number).where(
            CrmInvoice.org_id == row.org_id,
            CrmInvoice.series == series,
            CrmInvoice.seq.is_not(None),
        )
        order, dated = CrmInvoice.seq.desc(), CrmInvoice.year == year
    if format_of(row).yearly:
        found = found.where(dated)
    return db.scalar(found.order_by(order).limit(1))
