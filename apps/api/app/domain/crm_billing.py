"""The rules of the CRM's invoices (lot 3, ADR-060), without the database: amounts and VAT,
contract periods, quote parts, numbers, states, reminders and the mandatory mentions.

Amounts are in cents, rounded half away from zero (``-0,5 → -1``), the same on the screen."""

import calendar
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal
from typing import Any, Literal

VAT_RATES: tuple[int, ...] = (2000, 1000, 550, 210, 0)
REMINDER_DAYS: tuple[int, ...] = (7, 21)  # after the due date: first, then second reminder
CONTRACT_LOOKBACK_DAYS = 31
Period = tuple[date, date]
InvoiceState = Literal["draft", "issued", "sent", "partly_paid", "paid", "cancelled"]
_PER_YEAR = {"monthly": 12, "quarterly": 4, "yearly": 1}
_OPEN_STATES = ("issued", "sent", "partly_paid")
# the legal forms that carry a share capital; an EI or a micro-entreprise has none
_COMPANY_FORMS = frozenset(
    {
        "SA",
        "SAS",
        "SASU",
        "SARL",
        "SARLU",
        "EURL",
        "SCI",
        "SNC",
        "SCS",
        "SCA",
        "SCP",
        "SCOP",
        "SEM",
        "SELARL",
        "SELAS",
        "SELAFA",
        "SELCA",
    }
)


def round_cents(value: Decimal) -> int:
    return int(value.quantize(Decimal(1), rounding=ROUND_HALF_UP))


def line_total_cents(quantity: str | Decimal, price_cents: int) -> int:
    return round_cents(Decimal(str(quantity)) * price_cents)


def vat_breakdown(lines: Sequence[Mapping[str, Any]]) -> list[tuple[int, int, int]]:
    """(rate, base, VAT) per rate, highest rate first; the VAT is rounded once per rate."""
    bases: dict[int, int] = {}
    for line in lines:
        rate = int(line["vat_bp"])
        bases[rate] = bases.get(rate, 0) + line_total_cents(line["quantity"], line["price_cents"])
    return [
        (rate, base, round_cents(Decimal(base) * rate / 10_000))
        for rate, base in sorted(bases.items(), reverse=True)
    ]


def totals(lines: Sequence[Mapping[str, Any]]) -> tuple[int, int, int]:
    rows = vat_breakdown(lines)
    ht = sum(base for _, base, _ in rows)
    vat = sum(v for _, _, v in rows)
    return ht, vat, ht + vat


def _month_end(year: int, month: int) -> date:
    return date(year, month, calendar.monthrange(year, month)[1])


def billing_period(day: date, billing: str) -> Period:
    """The calendar month, quarter or year that contains ``day``."""
    if billing == "monthly":
        return date(day.year, day.month, 1), _month_end(day.year, day.month)
    if billing == "quarterly":
        first = 3 * ((day.month - 1) // 3) + 1
        return date(day.year, first, 1), _month_end(day.year, first + 2)
    return date(day.year, 1, 1), date(day.year, 12, 31)


def _days(start: date, end: date) -> int:
    return (end - start).days + 1


def period_amount(
    annual_price_cents: int,
    billing: str,
    period: Period,
    starts_on: date,
    last_day: date | None,
) -> tuple[int, int, int]:
    """(amount, days billed, days of the period): a period started or ended inside the
    contract is billed by its days."""
    start, end = period
    first = max(start, starts_on)
    last = min(end, last_day) if last_day else end
    billed = max(0, _days(first, last))
    total = _days(start, end)
    full = Decimal(annual_price_cents) / _PER_YEAR[billing]
    return round_cents(full * billed / total), billed, total


def due_periods(
    *,
    starts_on: date,
    last_day: date | None,
    billing: str,
    timing: str,
    after: date | None,
    today: date,
    lookback_days: int = CONTRACT_LOOKBACK_DAYS,
) -> list[Period]:
    """The periods of a contract to bill today: those that touch the contract, start after
    ``after`` (the last day already prepared), and fell due in the last ``lookback_days``.
    Due the day after the period's last day (« terme échu », ``end``) or on its first day
    (« terme à échoir », ``start``)."""
    found: list[Period] = []
    period = billing_period(starts_on, billing)
    while period[0] <= today and (last_day is None or period[0] <= last_day):
        start, end = period
        if after is None or start > after:
            if timing == "start":
                due = max(start, starts_on)
            else:
                due = (min(end, last_day) if last_day else end) + timedelta(days=1)
            if today - timedelta(days=lookback_days) < due <= today:
                found.append(period)
        period = billing_period(end + timedelta(days=1), billing)
    return found


def quote_part_amount(
    part: str,
    *,
    agreed_cents: int,
    invoiced_cents: int,
    percent_bp: int | None,
    amount_cents: int | None,
) -> int:
    """An advance (a share or an amount), a progress invoice (the share done so far, less
    what is invoiced) or the balance (what is left). The caller checks ``0 < amount ≤ left``."""
    if part == "balance":
        return agreed_cents - invoiced_cents
    share = round_cents(Decimal(agreed_cents) * (percent_bp or 0) / 10_000)
    if part == "advance":
        return amount_cents if amount_cents is not None else share
    return share - invoiced_cents


def format_number(prefix: str, year: int, seq: int) -> str:
    return f"{prefix}-{year}-{seq:04d}"


def next_seq(last_seq: int | None, start_year: int | None, start_seq: int | None, year: int) -> int:
    """The next number of the year; a starting number set for this year (an invoice book
    begun elsewhere) is used when it is higher."""
    following = (last_seq or 0) + 1
    if start_seq and start_year == year:
        return max(start_seq, following)
    return following


def invoice_state(
    status: str, sent_at: datetime | None, total_ttc_cents: int, paid_cents: int
) -> InvoiceState:
    if status == "cancelled":
        return "cancelled"
    if status == "draft":
        return "draft"
    if total_ttc_cents > 0 and paid_cents >= total_ttc_cents:
        return "paid"
    if paid_cents > 0:
        return "partly_paid"
    return "sent" if sent_at else "issued"


def is_late(state: InvoiceState, due_on: date | None, today: date) -> bool:
    return state in _OPEN_STATES and due_on is not None and due_on < today


def reminder_due(due_on: date, today: date, sent: int) -> int | None:
    """The reminder to propose (1 or 2), or None: the first a week after the due date, the
    second three weeks after; never a third."""
    if sent >= len(REMINDER_DAYS):
        return None
    if today >= due_on + timedelta(days=REMINDER_DAYS[sent]):
        return sent + 1
    return None


def needs_capital(legal_form: str | None) -> bool:
    if not legal_form:
        return False
    norm = legal_form.upper().replace(".", "").strip()
    if norm.startswith(("SOCIETE", "SOCIÉTÉ")):
        return True
    first = norm.replace("-", " ").replace(",", " ").split()
    return bool(first) and first[0] in _COMPANY_FORMS


@dataclass(frozen=True)
class Missing:
    key: str
    label: str


def _blank(value: Any) -> bool:
    return value is None or (isinstance(value, str) and not value.strip())


def missing_mentions(
    seller: Mapping[str, Any], settings: Mapping[str, Any], buyer: Mapping[str, Any]
) -> list[Missing]:
    """The mandatory mentions an invoice still lacks, in the order of the screen. None is
    ever made up: a missing one blocks the issue (rule 1 of the project)."""
    out: list[Missing] = []
    address = ("address_line", "postal_code", "city")
    if any(_blank(seller.get(k)) for k in address):
        out.append(Missing("company_address", "adresse de l'entreprise"))
    if _blank(seller.get("legal_form")):
        out.append(Missing("legal_form", "forme juridique"))
    if needs_capital(seller.get("legal_form")) and _blank(settings.get("capital")):
        out.append(Missing("capital", "capital social"))
    if _blank(settings.get("registry")):
        out.append(Missing("registry", "RCS ou RM et ville"))
    if settings.get("vat_regime") != "franchise" and _blank(settings.get("vat_number")):
        out.append(Missing("vat_number", "n° de TVA intracommunautaire"))
    if buyer.get("kind") == "individual" and _blank(settings.get("mediator")):
        out.append(Missing("mediator", "médiateur de la consommation"))
    if any(_blank(buyer.get(k)) for k in address):
        out.append(Missing("client_address", "adresse du client"))
    if buyer.get("kind") in ("company", "public") and _blank(buyer.get("siret")):
        out.append(Missing("client_siren", "SIRET du client"))
    return out
