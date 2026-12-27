"""Which companies a request goes to, and the price each one's own figures give (ADR-095)."""

from decimal import Decimal

from app.domain import towns
from app.domain.client_request import RequestLine
from app.domain.request_fit import (
    Cadence,
    Candidate,
    Catalogue,
    KnownService,
    MatchLineIn,
    MatchOut,
    PastLine,
    choose,
    picks_of,
    propose,
)

SAINT_ETIENNE = towns.find("42000", "Saint-Étienne")
LYON = towns.find("69003", "Lyon")
ROCHE = towns.find("42230", "Roche-la-Molière")


def company(key: str, town: towns.Town | None, **over: object) -> Candidate:
    given: dict[str, object] = {
        "key": key,
        "town": town,
        "department": "42",
        "radius_km": 30,
        "trades": frozenset({"nettoyage_locaux"}),
        "similar": 0,
        "recent": 0,
        **over,
    }
    return Candidate(**given)  # type: ignore[arg-type]


def chosen(*companies: Candidate, limit: int = 5) -> list[str]:
    assert SAINT_ETIENNE is not None
    found = choose(list(companies), "nettoyage_locaux", SAINT_ETIENNE, limit)
    return [str(f.key) for f in found]


def test_the_right_trade_near_enough() -> None:
    assert chosen(
        company("near", ROCHE),
        company("far", LYON),
        company("goes_far", LYON, radius_km=80),
        company("windows", ROCHE, trades=frozenset({"vitrerie"})),
    ) == ["near", "goes_far"]


def test_a_company_whose_town_is_unknown_stays_in_its_department() -> None:
    assert chosen(company("same", None), company("other", None, department="69")) == ["same"]


def test_who_did_this_kind_of_work_comes_first_then_who_was_asked_less() -> None:
    assert chosen(
        company("same_town", SAINT_ETIENNE),
        company("knows_schools", ROCHE, similar=3),
        company("asked_often", SAINT_ETIENNE, recent=8),
        limit=2,
    ) == ["knows_schools", "same_town"]


# ---------- the price ------------------------------------------------------------------------

CATALOGUE = Catalogue(
    hourly_rate_cents=2400,
    cadences={"C1": Cadence("Salles de classe", Decimal(300))},
    services={
        "P1": KnownService("Vitrerie", "m²", 250),
        "P2": KnownService("Heure d'agent", "heure", 2600),
        "P3": KnownService("Passage vitres", "passage", 18000),
        "P4": KnownService("Remise en état", "m²", 450),
    },
    past={
        "D1": PastLine("Entretien des locaux", "mois", 124000, "D-2026-0031", True),
        "D2": PastLine("Décapage", "m²", 600, "D-2026-0012", False),
    },
)


def line(unit: str, passes: int | None, surface: int | None = 1200) -> RequestLine:
    quantity = {"mois": 12, "m²": surface or 1}.get(unit, passes or 1)
    amount = None if passes is None else Decimal(passes)
    return RequestLine("1", "Entretien", unit, Decimal(quantity), amount, surface)


def offered(ln: RequestLine, **pick: str) -> tuple[int | None, str | None, bool]:
    out = propose(ln, MatchLineIn(id="1", **pick), CATALOGUE)
    return out.price_cents, out.source, out.to_check


def test_a_month_from_the_cadence_and_the_hourly_rate() -> None:
    price, source, to_check = offered(line("mois", 260), cadence="C1")
    assert price == 208000  # 1 200 ÷ 300 = 4 h × 260 ÷ 12 × 24 €
    assert source == (
        "Votre cadence « Salles de classe » : 1 200 m² à 300 m² par heure, 4 h par passage,"
        " 260 passages par an, à 24,00 € de l'heure"
    )
    assert to_check is False


def test_the_price_list_first() -> None:
    price, source, _ = offered(line("passage", 2), service="P1", cadence="C1")
    assert price == 300000
    assert source == "Votre liste de prix : « Vitrerie », 2,50 € le m², pour 1 200 m²"
    assert offered(line("passage", 2), service="P3")[0] == 18000
    assert offered(line("mois", 24), service="P3")[0] == 36000
    assert offered(line("m²", None), service="P4") == (
        450,
        "Votre liste de prix : « Remise en état », 4,50 € le m²",
        False,
    )


def test_an_hourly_price_needs_a_cadence() -> None:
    assert offered(line("mois", 260), service="P2", cadence="C1")[0] == 225333
    assert offered(line("mois", 260), service="P2") == (None, None, False)


def test_a_past_quote_gives_its_price_to_be_checked() -> None:
    price, source, to_check = offered(line("mois", 260), past="D1")
    assert (price, to_check) == (124000, True)  # another place, another surface
    assert source == (
        "Votre devis D-2026-0031, accepté : « Entretien des locaux », 1 240,00 € le mois."
        " À vérifier : ce n'était pas le même lieu"
    )
    assert offered(line("m²", None), past="D2")[0] == 600


def test_nothing_known_leaves_the_price_to_the_company() -> None:
    assert offered(line("mois", 260)) == (None, None, False)
    assert offered(line("mois", 260, None), cadence="C1") == (None, None, False)
    assert offered(line("forfait", None, None), service="P1") == (None, None, False)


def test_no_price_without_the_companys_own_rate() -> None:
    bare = Catalogue(None, CATALOGUE.cadences, {}, {})
    assert propose(line("mois", 260), MatchLineIn(id="1", cadence="C1"), bare).price_cents is None


def test_only_what_the_company_has_can_be_picked() -> None:
    lines = [line("mois", 260)]
    read = MatchOut.model_validate(
        {
            "lines": [
                {"id": "1", "cadence": "C9", "service": "P1", "past": "D1"},
                {"id": "7", "service": "P1"},
            ]
        }
    )
    assert picks_of(read, lines, CATALOGUE) == {
        "1": MatchLineIn(id="1", cadence=None, service="P1", past="D1")
    }
