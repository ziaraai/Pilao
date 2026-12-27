"""What a client asks for (marketplace, ADR-095): kept as it is written, made into the lines every
quote starts from, and shown without the client's phone or e-mail."""

from datetime import date
from decimal import Decimal
from typing import Any

import pytest
from pydantic import ValidationError

from app.domain.client_request import (
    Need,
    RequestReadOut,
    Service,
    check,
    lines_of,
    mask_contacts,
    place_kind,
    recurring,
    rhythm,
)

TEXT = (
    "Bonjour, je cherche une entreprise pour le nettoyage de notre école à Saint-Étienne (42000)."
    " 12 classes, les couloirs et 3 blocs sanitaires, environ 1 200 m². Tous les soirs après 18 h,"
    " du lundi au vendredi, à partir du 1er février. Et les vitres deux fois par an."
)
TODAY = date(2026, 12, 27)
READ: dict[str, Any] = {
    "covered": True,
    "trade": "nettoyage_locaux",
    "title": "Nettoyage d'une école",
    "postal_code": "42000",
    "city": "Saint-Étienne",
    "surface": "1 200",
    "details": ["12 classes", "3 blocs sanitaires"],
    "schedule": "le soir après 18 h, du lundi au vendredi",
    "starts_on": "2027-02-01",
    "services": [
        {"label": "Entretien des classes et des couloirs", "times": 5, "per": "week"},
        {"label": "Vitres", "times": 2, "per": "year"},
    ],
    "question": {"text": "Qui fournit les produits ?", "choices": ["L'entreprise", "Nous"]},
}


def read(**over: Any) -> Need:
    return check(RequestReadOut.model_validate({**READ, **over}), TEXT, TODAY)


def test_the_request_is_kept_as_it_is_written() -> None:
    need = read()
    assert (need.trade, need.title) == ("nettoyage_locaux", "Nettoyage d'une école")
    assert (need.postal_code, need.city, need.surface_m2) == ("42000", "Saint-Étienne", 1200)
    assert need.starts_on == date(2027, 2, 1)
    assert [(s.label, s.times, s.per) for s in need.services] == [
        ("Entretien des classes et des couloirs", 5, "week"),
        ("Vitres", 2, "year"),
    ]
    assert need.question is not None and need.question.choices == ["L'entreprise", "Nous"]


def test_what_is_not_written_is_never_kept() -> None:
    assert read(surface="1 500").surface_m2 is None  # a guess of the model
    assert read(surface=None).surface_m2 is None
    assert read(starts_on="2026-02-01").starts_on is None  # already past
    assert read(starts_on="février").starts_on is None
    assert read(details=["12 classes", "4 bureaux"]).details == ["12 classes"]
    assert read(postal_code="69001", city="Lyon").postal_code is None  # not a place it says


def test_the_postal_code_comes_from_the_town_when_it_has_only_one() -> None:
    text = "Nettoyage de bureaux à Saint-Chamond"
    need = check(
        RequestReadOut.model_validate(
            {**READ, "postal_code": None, "city": "Saint-Chamond", "surface": None}
        ),
        text,
        TODAY,
    )
    assert (need.postal_code, need.city) == ("42400", "Saint-Chamond")
    several = check(
        RequestReadOut.model_validate(
            {**READ, "postal_code": None, "city": "Saint-Étienne", "surface": None}
        ),
        "Nettoyage d'une école à Saint-Étienne",
        TODAY,
    )
    assert (several.postal_code, several.city) == (None, "Saint-Étienne")  # it is asked


def test_a_trade_pilao_does_not_have_is_said() -> None:
    assert read(trade="plomberie", covered=True).trade is None
    assert read(covered=False).trade is None


def test_a_service_without_a_known_rhythm_is_done_once() -> None:
    need = read(services=[{"label": "Débarras", "times": None, "per": None}])
    assert [(s.times, s.per) for s in need.services] == [(1, "once")]
    assert not recurring(need)
    assert read(services=[]).services[0].label == "Nettoyage d'une école"  # never an empty request


def test_a_regular_work_is_priced_over_twelve_months() -> None:
    lines = lines_of(read())
    assert [(ln.id, ln.label, ln.unit, ln.quantity) for ln in lines] == [
        ("1", "Entretien des classes et des couloirs (5 fois par semaine)", "mois", Decimal(12)),
        ("2", "Vitres (2 fois par an)", "passage", Decimal(2)),
    ]
    assert [ln.passes for ln in lines] == [260, 2]
    assert lines[0].surface_m2 == 1200 and lines[1].surface_m2 is None


def test_a_work_done_once_is_priced_by_its_surface_or_as_a_whole() -> None:
    once = {"label": "Remise en état", "times": 1, "per": "once"}
    [line] = lines_of(read(services=[once]))
    assert (line.label, line.unit, line.quantity) == ("Remise en état", "m²", Decimal(1200))
    [whole] = lines_of(read(services=[once], surface=None))
    assert (whole.unit, whole.quantity, whole.passes) == ("forfait", Decimal(1), None)


@pytest.mark.parametrize(
    ("times", "per", "said"),
    [
        (5, "week", "5 fois par semaine"),
        (7, "week", "tous les jours"),
        (1, "week", "1 fois par semaine"),
        (1, "month", "1 fois par mois"),
        (4, "year", "4 fois par an"),
        (1, "once", ""),
    ],
)
def test_the_rhythm_in_words(times: int, per: Any, said: str) -> None:
    assert rhythm(times, per) == said


def test_the_client_corrects_it_within_limits() -> None:
    need = read()
    data = need.model_dump(mode="json")
    assert Need.model_validate(data) == need  # stored, then read again
    for bad in (
        {"surface_m2": 0},
        {"services": []},
        {"title": "  "},
        {"services": [{"label": "x", "times": 40, "per": "week"}]},
    ):
        with pytest.raises(ValidationError):
            Need.model_validate({**data, **bad})
    assert Service(label=" Vitres  hautes ", times=1, per="once").label == "Vitres hautes"


def test_the_kind_of_place_is_read_in_the_words() -> None:
    assert place_kind("Nettoyage de l'école Jules-Ferry") == "school"
    assert place_kind("Entretien du GROUPE SCOLAIRE") == "school"
    assert place_kind("Parties communes, syndic Les Tilleuls") == "housing"
    assert place_kind("Nettoyage des bureaux") == "office"
    assert place_kind("Cabinet dentaire") == "health"
    assert place_kind("Auto-école du centre") is None
    assert place_kind("Nettoyage") is None


def test_a_phone_or_an_email_in_the_text_is_hidden() -> None:
    masked = mask_contacts(
        "Appelez-moi au 06 12 34 56 78 ou +33 6.12.34.56.78, ou marie.durand@ecole.fr."
        " Surface 1 200 m², 42000 Saint-Étienne, le 01/02/2027."
    )
    assert "06" not in masked and "33" not in masked and "@" not in masked
    assert masked.count("[masqué]") == 3
    assert "1 200 m²" in masked and "42000" in masked and "01/02/2027" in masked
