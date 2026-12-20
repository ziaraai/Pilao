"""The rules of the CRM (module CRM, lot 1, spec §5 to §7): margin, follow-ups, terms."""

from datetime import UTC, date, datetime

from app.domain.crm import (
    budget_bp,
    contract_flags,
    line_cost_cents,
    normalize_name,
    notice_deadline,
    planned_cost_cents,
    quote_flags,
    quote_margin_bp,
    success_rate_bp,
    term_end,
    valid_until,
)


def test_names_compare_without_case_accents_or_punctuation() -> None:
    assert normalize_name("  Mairie de Saint-Étienne ") == "mairie de saint etienne"
    assert normalize_name("RÉSIDENCE  les Tilleuls.") == "residence les tilleuls"


def test_an_hour_line_costs_the_labour_cost() -> None:
    hours = {"unit": "heure", "quantity": "10", "price_cents": 3000}
    assert line_cost_cents(hours, 2200) == 2200
    assert line_cost_cents({**hours, "cost_cents": 1800}, 2200) == 1800  # its own cost first
    assert line_cost_cents({"unit": "forfait", "price_cents": 900}, 2200) is None
    assert line_cost_cents(hours, None) is None


def test_the_margin_needs_every_cost() -> None:
    hours = {"unit": "heure", "quantity": "10", "price_cents": 3000}
    assert quote_margin_bp([hours], 2200) == 2667  # (30000 - 22000) / 30000
    lump = {"unit": "forfait", "quantity": "1", "price_cents": 5000}
    assert quote_margin_bp([hours, lump], 2200) is None
    option = {**lump, "option": True}
    assert quote_margin_bp([hours, option], 2200) == 2667  # options stay out
    assert quote_margin_bp([], 2200) is None
    free = {"unit": "forfait", "quantity": "1", "price_cents": 0, "cost_cents": 0}
    assert quote_margin_bp([free], None) is None  # nothing sold: no margin
    loss = {"unit": "u", "quantity": "2", "price_cents": 1000, "cost_cents": 1500}
    assert quote_margin_bp([loss], None) == -5000


def test_quote_flags() -> None:
    today = date(2026, 12, 16)
    sent = datetime(2026, 12, 8, 9, tzinfo=UTC)  # 8 days ago
    assert quote_flags("sent", sent, date(2027, 1, 30), today) == ["follow_up"]
    assert quote_flags("sent", sent, date(2026, 12, 20), today) == ["follow_up", "expiring"]
    assert quote_flags("sent", sent, date(2026, 12, 15), today) == ["expired"]
    assert quote_flags("sent", datetime(2026, 12, 14, tzinfo=UTC), None, today) == []
    assert quote_flags("accepted", sent, date(2026, 12, 15), today) == []
    assert valid_until(date(2026, 12, 1), 30) == date(2026, 12, 31)
    assert valid_until(None, 30) is None


def test_a_tacit_renewal_rolls_the_term_forward() -> None:
    today = date(2026, 12, 16)
    assert term_end(date(2025, 1, 1), True, today) == date(2027, 1, 1)
    assert term_end(date(2025, 1, 1), False, today) == date(2025, 1, 1)
    assert term_end(date(2026, 12, 16), True, today) == date(2026, 12, 16)
    assert term_end(date(2024, 2, 29), True, date(2025, 3, 10)) == date(2026, 2, 28)
    assert term_end(None, True, today) is None
    assert notice_deadline(date(2027, 1, 1), 90) == date(2026, 10, 3)
    assert notice_deadline(None, 90) is None


def test_contract_flags() -> None:
    today = date(2026, 12, 16)
    assert contract_flags("active", date(2027, 2, 1), date(2026, 12, 26), today) == [
        "notice_soon",
        "renewal_soon",
    ]
    assert contract_flags("active", date(2027, 6, 1), date(2027, 3, 3), today) == []
    assert contract_flags("active", date(2027, 2, 1), date(2026, 12, 1), today) == [
        "renewal_soon"
    ]  # the notice deadline is past: only the term is near
    assert contract_flags("stopped", date(2027, 2, 1), date(2026, 12, 26), today) == []
    assert contract_flags("active", None, None, today) == []


def test_success_rate() -> None:
    assert success_rate_bp(2, 1) == 6667
    assert success_rate_bp(0, 0) is None
    assert success_rate_bp(0, 3) == 0


def test_the_average_margin_is_weighted_by_the_amounts() -> None:
    from app.domain.crm import weighted_margin_bp

    assert weighted_margin_bp([(5000, 100_000), (1000, 300_000)]) == 2000
    assert weighted_margin_bp([(5000, 100_000), (None, 300_000), (3000, None)]) == 5000
    assert weighted_margin_bp([]) is None and weighted_margin_bp([(None, 1)]) is None


def test_the_planned_cost_of_a_quote() -> None:
    lines = [
        {"unit": "heure", "quantity": "10", "price_cents": 3_000},
        {"unit": "forfait", "quantity": "1", "price_cents": 50_000, "cost_cents": 20_000},
        {"unit": "forfait", "quantity": "1", "price_cents": 9_000, "option": True},
    ]
    assert planned_cost_cents(lines, 2_000) == 40_000  # the option left out
    assert planned_cost_cents(lines, None) is None  # an hour without labour cost
    assert planned_cost_cents([], 2_000) is None


def test_the_budget_used() -> None:
    assert budget_bp(10_000, 20_000) == 5000
    assert budget_bp(30_000, 20_000) == 15000  # over budget
    assert budget_bp(None, 20_000) is None and budget_bp(10_000, None) is None
    assert budget_bp(10_000, 0) is None
