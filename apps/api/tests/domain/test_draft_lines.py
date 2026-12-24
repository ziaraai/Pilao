"""The lines of a quote or an invoice in draft, changed by what a person says (ADR-083): which
line, and one discount that follows the lines."""

from decimal import Decimal
from typing import Any

import pytest

from app.domain import draft_lines as dl


def line(label: str, price: int, quantity: str = "1", **more: Any) -> dict[str, Any]:
    return {
        "label": label,
        "unit": "forfait",
        "quantity": quantity,
        "price_cents": price,
        "vat_bp": 2000,
        **more,
    }


VITRES = line("Nettoyage des vitres", 250, "120", unit="m²")
REMISE = line("Remise en état", 95_000)
COURANT = line("Nettoyage courant", 2_800, "10", unit="heure")
LINES = [VITRES, REMISE, COURANT]


@pytest.mark.parametrize(
    ("said", "found"),
    [
        ("vitres", [0]),
        ("les vitres", [0]),
        ("Remise en état", [1]),
        ("ligne 3", [2]),
        ("la ligne 3", [2]),
        ("3", [2]),
        ("la 2e ligne", [1]),
        ("la dernière", [2]),
        ("la première ligne", [0]),
        ("nettoyage", [0, 2]),  # two: the person says which
        ("nettoiage courant", [2]),  # heard a little wrong
        ("ligne 9", []),
        ("ligne 0", []),
        ("bardage", []),
    ],
)
def test_the_line_named(said: str, found: list[int]) -> None:
    assert dl.named(said, LINES) == found


def test_a_discount_is_named_too_never_the_remise_en_etat() -> None:
    lines = [*LINES, line("Remise 5 %", -7_650)]
    assert dl.named("la remise", lines) == [3]
    assert dl.named("remise en état", lines) == [1]
    assert dl.discounts(lines) == [3] and dl.discounts(LINES) == []


def test_all_the_lines_are_every_line_but_the_discount() -> None:
    lines = [*LINES, line("Remise 5 %", -7_650), line("Acompte", -100, origin="deduction")]
    assert dl.named("toutes les lignes", lines) == [0, 1, 2]
    assert dl.named("tous les prix", lines) == [0, 1, 2]


def test_a_discount_in_percent_is_one_line_counted_on_the_others() -> None:
    lines = dl.discounted(LINES, percent=Decimal(5))
    assert lines[:3] == LINES
    assert lines[3] == {
        "label": "Remise 5 %",
        "unit": "forfait",
        "quantity": "1",
        "price_cents": -7_650,  # 5 % of 300 + 950 + 280
        "vat_bp": 2000,
    }
    again = dl.discounted(lines, percent=Decimal("7.5"))  # replaced, never added to the first
    assert [x["label"] for x in again[3:]] == ["Remise 7,5 %"]
    assert again[3]["price_cents"] == -11_475
    assert dl.discounted(again, percent=Decimal(0)) == LINES  # no more discount


def test_a_discount_in_euros_or_a_total_wanted() -> None:
    assert dl.discounted(LINES, cents=5_000)[3]["label"] == "Remise"
    lines = dl.discounted(LINES, total=140_000)
    assert lines[3]["label"] == "Remise" and lines[3]["price_cents"] == -13_000
    assert dl.total(lines) == 140_000
    assert dl.discounted(lines, total=153_000) == LINES  # the total without any
    with pytest.raises(dl.TooHigh):
        dl.discounted(LINES, total=160_000)  # above: a discount cannot raise it
    with pytest.raises(dl.TooHigh):
        dl.discounted(LINES, cents=160_000)  # more than the document


def test_an_option_and_a_deduction_are_not_discounted() -> None:
    option = line("Vitres du toit", 40_000, option=True)
    advance = line("Acompte déjà facturé", -30_000, origin="deduction")
    lines = dl.discounted([REMISE, option, advance], percent=Decimal(10))
    assert lines[-1]["price_cents"] == -9_500
    assert dl.total(lines) == 95_000 - 30_000 - 9_500
    # a total wanted counts the advance: it is what the client will read
    assert dl.total(dl.discounted([REMISE, option, advance], total=60_000)) == 60_000


def test_each_vat_rate_has_its_own_discount() -> None:
    ten = line("Entretien du logement", 50_000, vat_bp=1000)
    lines = dl.discounted([REMISE, ten], percent=Decimal(10))
    assert [(x["price_cents"], x["vat_bp"]) for x in lines[2:]] == [(-9_500, 2000), (-5_000, 1000)]
    shared = dl.discounted([REMISE, ten], cents=1_000)
    assert [(x["price_cents"], x["vat_bp"]) for x in shared[2:]] == [(-655, 2000), (-345, 1000)]


def test_the_discount_in_percent_follows_the_lines_one_in_euros_stays() -> None:
    before = dl.discounted(LINES, percent=Decimal(5))
    after = [{**before[0], "quantity": "200"}, *before[1:]]
    assert dl.followed(before, after)[3]["price_cents"] == -8_650  # 5 % of 500 + 950 + 280
    fixed = dl.discounted(LINES, cents=5_000)
    after = [{**fixed[0], "quantity": "200"}, *fixed[1:]]
    assert dl.followed(fixed, after) == after
    # « Remise 5 % » typed by hand with another amount: the person's own, not touched
    typed = [*LINES, line("Remise 5 %", -7_000)]
    after = [{**typed[0], "quantity": "200"}, *typed[1:]]
    assert dl.followed(typed, after) == after


def test_the_ht_of_a_total_wanted_with_the_vat() -> None:
    assert dl.ht_of(120_000, 2000) == 100_000
    assert dl.ht_of(125_000, 2000) == 104_167  # 1 041,67 + 208,33
    assert dl.ht_of(10_550, 550) == 10_000
    assert dl.ht_of(90_000, 0) == 90_000


def test_a_price_raised_or_lowered() -> None:
    assert dl.raised(250, Decimal(10)) == 275
    assert dl.raised(250, Decimal("-2.5")) == 244  # 243,75
