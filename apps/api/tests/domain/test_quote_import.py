"""What Pilao keeps of a quote it reads: only what is written, checked by the sums."""

from datetime import date
from typing import Any

import pytest

from app.domain import quote_import as qi

EXCEL = """Feuille : Devis
ENG PRO | SIREN 903338889
Devis n° | EG-2025-041 | Date | 12/03/2025
Client : | Syndic Les Tilleuls | 4 place Bellecour | 69002 Lyon
contact@tilleuls.fr | 04 72 00 00 00
Désignation | Unité | Qté | PU HT | Total HT
Nettoyage des parties communes | m2 | 120 | 2.5 | 300
Vitrerie | h | 4 | 32,50 | 130,00
Total HT | 430
TVA 20% | 86
Total TTC | 516
Valable 30 jours"""

CLEANING = {
    "label": "Nettoyage des parties communes",
    "unit": "m2",
    "quantity": "120",
    "unit_price": "2,50 €",
    "total": "300,00 €",
}
WINDOWS = {
    "label": "Vitrerie",
    "unit": "h",
    "quantity": "4",
    "unit_price": "32,50",
    "total": "130",
}
CLIENT = {
    "name": "Syndic Les Tilleuls",
    "address_line": "4 place Bellecour",
    "postal_code": "69002",
    "city": "Lyon",
    "email": "contact@tilleuls.fr",
    "phone": "04 72 00 00 00",
}
US = qi.Company(name="ENG PRO", siren="903338889")
TODAY = date(2026, 12, 24)


def _found(text: str | None = EXCEL, **over: Any) -> qi.Found:
    data: dict[str, Any] = {
        "is_quote": True,
        "issuer_name": "ENG PRO",
        "client": CLIENT,
        "title": "Nettoyage des parties communes",
        "number": "EG-2025-041",
        "issued_on": "2025-03-12",
        "validity_days": 30,
        "lines": [CLEANING, WINDOWS],
        "vat_rates": ["20 %"],
        "total_ht": "430,00",
        "total_ttc": "516,00",
    }
    return qi.check(qi.QuoteReadOut.model_validate({**data, **over}), text, US, TODAY)


def _on(found: qi.Found, place: str) -> list[str]:
    return [n.text for n in found.notes if n.on == place]


def test_a_clean_quote_is_kept_whole_with_nothing_to_check() -> None:
    found = _found()
    assert found.number == "EG-2025-041" and found.issued_on == date(2025, 3, 12)
    assert found.client["name"] == "Syndic Les Tilleuls" and found.client["city"] == "Lyon"
    assert [(x.unit, x.quantity, x.price_cents) for x in found.lines] == [
        ("m²", "120", 250),
        ("heure", "4", 3250),
    ]
    assert (found.vat_bp, found.validity_days, found.total_ht_cents) == (2000, 30, 43000)
    assert found.notes == []


def test_what_the_file_does_not_say_is_not_kept() -> None:
    found = _found(
        number="EG-2025-999",
        issued_on="2024-01-01",
        client={"name": "Régie Dupont", "siret": "73282932000074", "email": "x@dupont.fr"},
    )
    assert found.number is None and found.issued_on is None
    assert found.client == {}
    assert _on(found, "number") and _on(found, "issued_on") and _on(found, "client.name")


def test_the_company_is_never_its_own_client() -> None:
    found = _found(client={"name": "Eng-Pro", "siret": "90333888900019"})
    assert found.client == {} and _on(found, "client.name")


def test_a_quote_of_another_company_is_told() -> None:
    text = EXCEL.replace("ENG PRO", "Propreté Durand")
    assert "Propreté Durand" in _on(_found(text, issuer_name="Propreté Durand"), "file")[0]
    assert _on(_found(text, issuer_name=None), "file") == []
    assert _on(_found(issuer_name="ENG PRO SAS"), "file") == []


def test_something_else_than_a_quote_is_told() -> None:
    assert _on(_found(is_quote=False), "file")


def test_a_line_whose_sum_is_wrong_and_a_total_that_differs_are_told() -> None:
    found = _found(lines=[{**WINDOWS, "total": "300"}])
    assert "130,00" in _on(found, "lines.0")[0] and "300,00" in _on(found, "lines.0")[0]
    assert "430,00" in _on(found, "total")[0]


def test_a_missing_price_is_worked_out_only_when_the_sum_gives_it() -> None:
    lines = [
        {"label": "Vitrerie", "unit": "h", "quantity": "4", "total": "130"},
        {"label": "Nettoyage des parties communes", "total": "300,00"},
        {"label": "Nettoyage des parties communes", "unit": "m2", "quantity": "120"},
    ]
    found = _found(lines=lines)
    assert [(x.unit, x.quantity, x.price_cents) for x in found.lines] == [
        ("heure", "4", 3250),
        ("forfait", "1", 30000),
        ("m²", "120", 0),
    ]
    assert _on(found, "lines.0") == [] and _on(found, "lines.1") == []
    assert _on(found, "lines.2")


def test_a_total_that_no_unit_price_gives_becomes_a_lump_sum() -> None:
    line = {"label": "Vitrerie", "unit": "h", "quantity": "7", "total": "130"}
    found = _found(lines=[line], total_ht="130", total_ttc=None)
    kept = found.lines[0]
    assert (kept.label, kept.unit, kept.quantity, kept.price_cents) == (
        "Vitrerie (7 heure)",
        "forfait",
        "1",
        13000,
    )
    assert _on(found, "lines.0")


def test_a_title_is_not_a_line_and_an_included_service_costs_nothing() -> None:
    lines = [
        {"label": "Lot 1 : parties communes"},
        {"label": "Évacuation des déchets", "quantity": "1", "unit_price": "inclus"},
        WINDOWS,
    ]
    text = EXCEL + "\nÉvacuation des déchets | inclus"
    found = _found(text, lines=lines, total_ht="130", total_ttc=None)
    assert [(x.label, x.price_cents) for x in found.lines] == [
        ("Évacuation des déchets", 0),
        ("Vitrerie", 3250),
    ]
    assert found.notes == []


def test_an_option_stays_out_of_the_total() -> None:
    found = _found(lines=[CLEANING, {**WINDOWS, "option": True}], total_ht="300", total_ttc=None)
    assert found.total_ht_cents == 30000 and _on(found, "total") == []


def test_a_line_that_the_file_does_not_have_is_told() -> None:
    line = {**WINDOWS, "unit_price": "99,00", "total": "396"}
    assert _on(_found(lines=[line]), "lines.0")


def test_a_discount_is_a_line_below_zero_so_that_the_total_stays_true() -> None:
    text = EXCEL.replace("Total HT | 430", "Remise | 30\nTotal HT | 400")
    found = _found(text, discount="30", total_ht="400", total_ttc=None)
    last = found.lines[-1]
    assert (last.label, last.unit, last.price_cents) == ("Remise", "forfait", -3000)
    assert found.total_ht_cents == 40000 and found.notes == []


@pytest.mark.parametrize(
    ("written", "unit"),
    [("M2", "m²"), ("h.", "heure"), ("Fft", "forfait"), ("ENS", "forfait"), ("U", "u")]
    + [("ml", "ml"), ("jours", "jour"), ("pce", "u"), ("m³", "m³"), ("rouleau", None)],
)
def test_units_are_written_the_pilao_way(written: str, unit: str | None) -> None:
    assert qi.unit_of(written) == unit


def test_an_unknown_unit_is_told() -> None:
    line = {**WINDOWS, "unit": "rouleau"}
    found = _found(lines=[line], total_ht="130", total_ttc=None)
    assert found.lines[0].unit == "u" and "rouleau" in _on(found, "lines.0")[0]


def test_two_vat_rates_keep_the_heavier_one_and_say_so() -> None:
    lines = [{**WINDOWS, "vat": "10 %"}, {**CLEANING, "vat": "20"}]
    found = _found(lines=lines, vat_rates=["10 %", "20 %"], total_ttc=None)
    assert found.vat_bp == 2000 and "10 %" in _on(found, "vat")[0]


def test_vat_not_applicable_or_found_from_the_totals() -> None:
    assert _found(vat_rates=["0"], total_ttc="430").vat_bp == 0
    from_totals = _found(vat_rates=[], total_vat="86")
    assert from_totals.vat_bp == 2000 and _on(from_totals, "vat") == []
    nothing = _found(vat_rates=[], total_ttc=None)
    assert nothing.vat_bp == 2000 and _on(nothing, "vat")


def test_prices_with_the_tax_in_them_are_told() -> None:
    lines = [{**WINDOWS, "unit_price": "129", "total": "516"}]
    assert "TTC" in _on(_found(None, lines=lines), "total")[0]


def test_a_photo_asks_to_check_what_no_sum_confirms() -> None:
    found = _found(None)
    assert found.number == "EG-2025-041" and found.client["email"] == "contact@tilleuls.fr"
    assert _on(found, "number") and _on(found, "issued_on") and _on(found, "client.name")
    assert _on(found, "lines.0") == [] and _on(found, "total") == []  # the sums confirm them
    line = {"label": "Vitrerie", "quantity": "4", "unit_price": "32,50"}
    assert _on(_found(None, lines=[line], total_ht=None, total_ttc=None), "lines.0")


@pytest.mark.parametrize("written", ["2525-03-12", "1925-03-12", "pas lue", "2027-01-15"])
def test_an_absurd_date_is_not_the_date_of_a_quote(written: str) -> None:
    assert _found(None, issued_on=written).issued_on is None


def test_the_validity_from_a_last_day() -> None:
    text = EXCEL.replace("Valable 30 jours", "Valable jusqu'au 11/05/2025")
    assert _found(text, validity_days=None, valid_until="2025-05-11").validity_days == 60


@pytest.mark.parametrize(
    ("written", "cents"),
    [
        ("1 234,56 €", 123456),
        ("1\u202f234,5", 123450),
        ("1.234,56", 123456),
        ("1,234.56", 123456),
        ("1234.5", 123450),
        ("12", 1200),
        ("- 50,00", -5000),
        ("gratuit", None),
        ("", None),
    ],
)
def test_amounts_as_people_write_them(written: str, cents: int | None) -> None:
    assert qi.cents_of(written) == cents


def test_the_client_is_found_by_its_siret_then_its_name_then_its_e_mail() -> None:
    known = [
        qi.Known("a", "Syndic Les Tilleuls", None, None),
        qi.Known("b", "Régie Dupont", "73282932000074", "contact@dupont.fr"),
    ]
    assert qi.same_client({"siret": "73282932000074", "name": "Autre"}, known) == ["b"]
    assert qi.same_client({"name": "SYNDIC LES TILLEULS"}, known) == ["a"]
    assert qi.same_client({"name": "Dupont", "email": "Contact@dupont.fr"}, known) == ["b"]
    assert qi.same_client({"name": "Personne"}, known) == []
    twins = [*known, qi.Known("c", "Syndic les tilleuls", None, None)]
    assert qi.same_client({"name": "Syndic Les Tilleuls"}, twins) == ["a", "c"]


def _serious(found: qi.Found) -> list[str]:
    return [n.on for n in found.notes if n.serious]


def test_an_amount_that_does_not_hold_is_serious() -> None:
    assert _serious(_found(None)) == []  # a photo: to look at, but its sums are right
    assert _serious(_found(total_ht="999")) == ["total"]
    assert _serious(_found(lines=[CLEANING, {**WINDOWS, "total": "150"}], total_ht="430")) == [
        "lines.1"
    ]
    assert _serious(_found(lines=[], total_ht="430")) == ["total"]
    assert _serious(_found(is_quote=False)) == ["file"]
    assert _serious(_found(vat_rates=[], total_ttc=None)) == []  # 20 % by default: told
    assert _serious(_found(issuer_name="Autre SARL")) == []


@pytest.mark.parametrize(
    ("name", "siret", "kind"),
    [
        ("Mairie de Lyon", None, "public"),
        ("Mme Durand", None, "individual"),
        ("M. Petit", None, "individual"),
        ("Monsieur Bricolage", "12345678900012", "company"),
        ("Mrs Clean", None, "company"),
        ("Syndic Les Tilleuls", None, "company"),
    ],
)
def test_the_kind_of_a_client(name: str, siret: str | None, kind: str) -> None:
    assert qi.kind_of(name, siret) == kind
