"""The rules of the CRM's invoices (lot 3): amounts, VAT per rate, periods, numbers, states,
reminders and mandatory mentions."""

from datetime import UTC, date, datetime
from decimal import Decimal

from app.domain.crm_billing import (
    billing_period,
    due_periods,
    format_number,
    invoice_state,
    is_late,
    line_total_cents,
    missing_mentions,
    needs_capital,
    next_seq,
    period_amount,
    quote_part_amount,
    reminder_due,
    totals,
    vat_breakdown,
)


def test_line_totals_round_half_away_from_zero() -> None:
    assert line_total_cents("2.5", 1999) == 4998
    assert line_total_cents("0.5", -1001) == -501
    assert line_total_cents(Decimal(3), 1500) == 4500


def test_vat_is_counted_per_rate() -> None:
    lines = [
        {"quantity": "1", "price_cents": 10_000, "vat_bp": 2000},
        {"quantity": "2", "price_cents": 2_500, "vat_bp": 1000},
        {"quantity": "1", "price_cents": -1_000, "vat_bp": 2000},
    ]
    assert vat_breakdown(lines) == [(2000, 9_000, 1_800), (1000, 5_000, 500)]
    assert totals(lines) == (14_000, 2_300, 16_300)


def test_billing_periods() -> None:
    assert billing_period(date(2027, 2, 14), "monthly") == (date(2027, 2, 1), date(2027, 2, 28))
    assert billing_period(date(2027, 2, 14), "quarterly") == (date(2027, 1, 1), date(2027, 3, 31))
    assert billing_period(date(2027, 2, 14), "yearly") == (date(2027, 1, 1), date(2027, 12, 31))


def test_a_started_period_is_prorated_by_days() -> None:
    jan = (date(2027, 1, 1), date(2027, 1, 31))
    assert period_amount(1_200_000, "monthly", jan, date(2027, 1, 1), None) == (100_000, 31, 31)
    assert period_amount(1_200_000, "monthly", jan, date(2027, 1, 15), None) == (54_839, 17, 31)
    mar = (date(2027, 3, 1), date(2027, 3, 31))
    assert period_amount(1_200_000, "monthly", mar, date(2026, 1, 1), date(2027, 3, 10)) == (
        32_258,
        10,
        31,
    )
    q1 = (date(2027, 1, 1), date(2027, 3, 31))
    assert period_amount(1_200_000, "quarterly", q1, date(2026, 1, 1), None) == (300_000, 90, 90)


def test_due_periods_at_the_end_or_the_start() -> None:
    kw = {"starts_on": date(2027, 1, 15), "last_day": None, "billing": "monthly", "after": None}
    jan, feb = (date(2027, 1, 1), date(2027, 1, 31)), (date(2027, 2, 1), date(2027, 2, 28))
    assert due_periods(**kw, timing="end", today=date(2027, 1, 31)) == []
    assert due_periods(**kw, timing="end", today=date(2027, 2, 1)) == [jan]
    assert due_periods(**kw, timing="start", today=date(2027, 1, 15)) == [jan]
    assert due_periods(**kw, timing="start", today=date(2027, 2, 1)) == [jan, feb]
    assert due_periods(
        **{**kw, "after": date(2027, 1, 31)}, timing="start", today=date(2027, 2, 1)
    ) == [feb]


def test_due_periods_stop_at_the_end_and_look_back_31_days() -> None:
    ended = due_periods(
        starts_on=date(2026, 1, 1),
        last_day=date(2027, 3, 10),
        billing="monthly",
        timing="end",
        after=None,
        today=date(2027, 3, 11),
    )
    # February fell due on 1 March, inside the 31 days; nothing after the end (no April)
    assert ended == [
        (date(2027, 2, 1), date(2027, 2, 28)),
        (date(2027, 3, 1), date(2027, 3, 31)),
    ]
    old = due_periods(
        starts_on=date(2025, 1, 1),
        last_day=None,
        billing="monthly",
        timing="end",
        after=None,
        today=date(2027, 6, 1),
    )
    assert old == [(date(2027, 5, 1), date(2027, 5, 31))]


def test_quote_parts() -> None:
    kw = {"agreed_cents": 1_000_000, "amount_cents": None}
    assert quote_part_amount("advance", invoiced_cents=0, percent_bp=3000, **kw) == 300_000
    assert quote_part_amount("progress", invoiced_cents=300_000, percent_bp=6000, **kw) == 300_000
    assert quote_part_amount("balance", invoiced_cents=600_000, percent_bp=None, **kw) == 400_000
    assert (
        quote_part_amount(
            "advance",
            agreed_cents=1_000_000,
            invoiced_cents=0,
            percent_bp=None,
            amount_cents=250_000,
        )
        == 250_000
    )


def test_numbers() -> None:
    assert format_number("F", 2027, 1) == "F-2027-0001"
    assert next_seq(None, None, None, 2027) == 1
    assert next_seq(41, None, None, 2027) == 42
    assert next_seq(None, 2027, 118, 2027) == 118
    assert next_seq(130, 2027, 118, 2027) == 131
    assert next_seq(None, 2026, 118, 2027) == 1


def test_states_late_and_reminders() -> None:
    t = datetime(2027, 1, 12, 9, tzinfo=UTC)
    assert invoice_state("draft", None, 1000, 0) == "draft"
    assert invoice_state("issued", None, 1000, 0) == "issued"
    assert invoice_state("issued", t, 1000, 0) == "sent"
    assert invoice_state("issued", t, 1000, 400) == "partly_paid"
    assert invoice_state("issued", None, 1000, 1000) == "paid"
    assert invoice_state("cancelled", t, 1000, 0) == "cancelled"
    assert is_late("sent", date(2027, 2, 10), date(2027, 2, 11)) is True
    assert is_late("sent", date(2027, 2, 10), date(2027, 2, 10)) is False
    assert is_late("paid", date(2027, 2, 10), date(2027, 3, 1)) is False
    due = date(2027, 2, 10)
    assert reminder_due(due, date(2027, 2, 16), 0) is None
    assert reminder_due(due, date(2027, 2, 17), 0) == 1
    assert reminder_due(due, date(2027, 3, 2), 1) is None
    assert reminder_due(due, date(2027, 3, 3), 1) == 2
    assert reminder_due(due, date(2027, 4, 1), 2) is None


def test_mentions() -> None:
    seller = {
        "name": "Net Pro",
        "legal_form": "SAS",
        "address_line": "12 rue des Lilas",
        "postal_code": "69003",
        "city": "Lyon",
    }
    settings = {
        "vat_number": "FR44732829320",
        "capital": "10 000 €",
        "registry": "RCS Lyon",
        "vat_regime": "normal",
        "mediator": None,
    }
    buyer = {
        "kind": "company",
        "address_line": "1 place Bellecour",
        "postal_code": "69002",
        "city": "Lyon",
        "siret": "73282932000074",
    }
    assert missing_mentions(seller, settings, buyer) == []
    keys = [
        m.key
        for m in missing_mentions(
            {**seller, "legal_form": None},
            {**settings, "vat_number": None, "capital": None},
            {**buyer, "siret": None},
        )
    ]
    assert keys == ["legal_form", "vat_number", "client_siren"]
    franchise = {**settings, "vat_regime": "franchise", "vat_number": None}
    person = {**buyer, "kind": "individual", "siret": None}
    assert [m.key for m in missing_mentions(seller, franchise, person)] == ["mediator"]
    assert needs_capital("SAS") and needs_capital("sarl") and needs_capital("SASU")
    assert not needs_capital("EI") and not needs_capital(None)
    assert not needs_capital("Entreprise individuelle")
