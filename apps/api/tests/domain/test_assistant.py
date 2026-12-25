"""What the assistant says and understands without any AI (ADR-069)."""

import uuid
from datetime import date
from decimal import Decimal

import pytest

from app.domain import assistant
from app.domain.assistant import (
    close_enough,
    days_named,
    duration,
    euros,
    hours_said,
    long_day,
    percent,
    ref_in,
    ref_of,
    said_words,
    screen_of,
    unknown_figures,
    unknown_phones,
)


def test_amounts_dates_and_durations_are_ready_to_say() -> None:
    assert euros(93_600) == "936,00 €"
    assert euros(123_456_789) == "1 234 567,89 €"
    assert euros(-5) == "-0,05 €"
    assert euros(None) is None
    assert percent(6_250) == "62,5 %"
    assert percent(10_000) == "100 %"
    assert percent(None) is None
    assert long_day(date(2026, 12, 22)) == "mardi 22 décembre 2026"
    assert long_day(date(2027, 1, 1)) == "vendredi 1er janvier 2027"
    assert long_day(None) is None
    assert duration(0) == "0 min"
    assert duration(45) == "45 min"
    assert duration(150) == "2 h 30"
    assert duration(180) == "3 h"


def test_the_days_a_person_names() -> None:
    """« cette semaine » is given by Pilao: a model is bad at calendars."""
    named = days_named(date(2026, 12, 22))  # a Tuesday
    assert named["aujourd'hui"] == ("2026-12-22", "2026-12-22")
    assert named["hier"] == ("2026-12-21", "2026-12-21")
    assert named["demain"] == ("2026-12-23", "2026-12-23")
    assert named["cette semaine"] == ("2026-12-21", "2026-12-27")
    assert named["la semaine dernière"] == ("2026-12-14", "2026-12-20")
    assert named["la semaine prochaine"] == ("2026-12-28", "2027-01-03")
    assert named["ce mois"] == ("2026-12-01", "2026-12-31")
    assert named["le mois dernier"] == ("2026-11-01", "2026-11-30")
    assert named["le mois prochain"] == ("2027-01-01", "2027-01-31")
    assert named["cette année"] == ("2026-01-01", "2026-12-31")
    assert named["jeudi"] == ("2026-12-24", "2026-12-24")  # the coming one
    assert named["mardi"] == ("2026-12-22", "2026-12-22")  # today counts
    assert named["lundi"] == ("2026-12-28", "2026-12-28")


def test_the_words_that_name_a_record() -> None:
    assert said_words("le chantier Dupont") == "dupont"
    assert said_words("la facture de l'école Jean-Macé") == "ecole jean mace"
    assert said_words("devis D-2026-0041") == "2026 0041"
    assert said_words("le devis n° 41") == "41"
    assert said_words("chantier") == "chantier"  # nothing else: the word itself
    assert said_words("  ") == ""


def test_a_name_heard_wrong_is_close() -> None:
    assert close_enough("Dupond", ["Dupont SA", "Lyon"])
    assert close_enough("residense tilleul", ["Résidence Les Tilleuls"])
    assert not close_enough("Martin", ["Dupont SA", "Lyon"])
    assert not close_enough("Dupond Marseille", ["Dupont SA", "Lyon"])  # every word counts
    assert not close_enough("", ["Dupont SA"])


def test_a_short_reference() -> None:
    row = uuid.UUID("a1b2c3d4-0000-4000-8000-000000000001")
    assert ref_of(row) == "r-a1b2c3d4"
    assert ref_in("r-a1b2c3d4") == "a1b2c3d4"
    assert ref_in(" R-A1B2C3D4 ") == "a1b2c3d4"
    assert ref_in("Dupont") is None
    assert ref_in("20260041") is None  # a number someone says, not a reference


def test_the_open_screen_gives_the_record() -> None:
    row = "3f0e2d1c-0000-4000-8000-000000000001"
    assert screen_of(f"/crm/chantiers/{row}") == ("project", row)
    assert screen_of(f"/crm/devis/{row}?x=1") == ("quote", row)
    assert screen_of(f"/dossiers/{row}?onglet=prix") == ("bid", row)
    assert screen_of("/crm/devis/nouveau") is None
    assert screen_of("/crm/devis") is None
    assert screen_of("https://ailleurs.fr/crm/devis") is None
    assert screen_of(None) is None


def test_a_figure_that_pilao_did_not_give() -> None:
    given = ['{"montant": "4 800,00 €", "marge": "31,5 %"}', "fais-le à 12 euros de l'heure"]
    assert unknown_figures("Le devis est à 4 800 € HT, 31,5 % de marge.", given) == []
    assert unknown_figures("À 12 € de l'heure.", given) == []
    assert unknown_figures("Le devis est à 4 900 €.", given) == ["4 900 €"]
    assert unknown_figures("La marge est de 32 %.", given) == ["32 %"]
    assert unknown_figures("Trois devis, dont 2 envoyés.", given) == []  # not money


def test_the_kind_of_record_is_heard_in_the_words() -> None:
    assert assistant.kind_said("le devis Dupont") == "quote"
    assert assistant.kind_said("la facture de l'école") == "invoice"
    assert assistant.kind_said("ce chantier") == "project"
    assert assistant.kind_said("l'appel d'offres de la mairie") == "bid"
    assert assistant.kind_said("Dupont") is None
    assert assistant.kind_said("la facture du chantier Dupont") is None  # two kinds: not sure


def test_a_name_is_told_from_a_longer_one() -> None:
    assert assistant.holds_words("dupont", ["Dupont SA"])
    assert not assistant.holds_words("dupont", ["Duponteau"])
    assert assistant.holds_words("d 2026 0001", ["Devis D-2026-0001 · brouillon"])
    assert not assistant.holds_words("d 2026 0001", ["Devis D-2026-00011"])


def test_the_units_as_people_say_them() -> None:
    said = {
        "heures": "heure",
        "h": "heure",
        "m2": "m²",
        "mètres carrés": "m²",
        "Forfait": "forfait",
    }
    assert {k: assistant.unit_of(k) for k in said} == said
    assert assistant.unit_of("unités") == "u" and assistant.unit_of("passages") == "passage"
    assert assistant.unit_of("palette") is None and assistant.unit_of(None) is None


def test_a_number_the_person_said() -> None:
    said = ["un devis à 1 200,50 euros", "ou 480 la journée, avec 30 % d'acompte"]
    for value in ("1200.5", "480", "30"):
        assert assistant.number_said(Decimal(value), said), value
    assert not assistant.number_said(Decimal(48), said)
    assert not assistant.number_said(Decimal("200.5"), said)


def test_a_month_is_told_in_french() -> None:
    assert assistant.long_month("2026-12") == "décembre 2026"


@pytest.mark.parametrize(
    "text",
    [
        "ce dossier",
        "ce marché",
        "cet appel d'offres",
        "cette facture",
        "l'écran ouvert",
        "le devis",
        "celui-ci",
        "l'analyse de ce dossier",
        "le chantier ouvert à l'écran",
    ],
)
def test_the_one_on_the_screen(text: str) -> None:
    assert assistant.this_one(text)


@pytest.mark.parametrize("text", ["", "Dupont", "ce dossier de la mairie", "le devis n° 41", "r-1"])
def test_a_name_is_not_the_one_on_the_screen(text: str) -> None:
    assert not assistant.this_one(text)


@pytest.mark.parametrize(
    ("answer", "said", "known"),
    [
        ("04 78 11 12 13", "le téléphone c'est le 0478 111213", True),
        ("850 000 €", "on a fait 850000 euros", True),
        ("12 rue de la Paix, 69001 Lyon", "douze rue de la Paix à Lyon 69001", True),
        ("Lyon", "à Lyon", True),  # no number: nothing to check
        ("850 000 €", "je ne sais pas", False),
        ("14 salariés", "on est une petite équipe", False),
    ],
)
def test_the_numbers_of_an_answer_were_said(answer: str, said: str, known: bool) -> None:
    assert assistant.digits_said(answer, [said]) is known


@pytest.mark.parametrize(
    ("hours", "said", "known"),
    [
        ("2.5", "2 h 30 par jour", True),
        ("2.5", "mets 2h30 au gymnase", True),
        ("2.5", "deux heures et demie par jour", True),
        ("2.5", "2,5 h", True),
        ("0.5", "une demi-heure par passage", True),
        ("0.75", "45 minutes", True),
        ("0.75", "trois quarts d'heure", True),
        ("1.25", "une heure et quart", True),
        ("0.33", "20 min", True),
        ("3", "trois heures", True),
        ("1", "une heure par jour", True),
        ("2", "2 h 30 par jour", False),
        ("4", "deux heures et demie", False),
        ("30", "2 h 30", False),
    ],
)
def test_the_hours_a_person_said(hours: str, said: str, known: bool) -> None:
    assert hours_said(Decimal(hours), [said]) is known


def test_a_phone_number_of_nowhere_is_seen() -> None:
    given = ["Tél. +33 4 77 59 31 41, et 06.12.34.56.78"]
    for said in ("04 77 59 31 41", "0477593141", "+33 6 12 34 56 78", "le 06-12-34-56-78."):
        assert unknown_phones(f"Appelez {said}", given) == [], said
    assert unknown_phones("Tél. : 04 77 59 31 42", given) == ["04 77 59 31 42"]
    assert unknown_phones("SIRET 12345678900019, 42000 Saint-Étienne, 2026", given) == []
