"""The quotes of a request in the client's own order, with the reason of each place (ADR-095)."""

from datetime import date

from app.domain.request_ranking import Facts, over_a_year, places_of, rank

WANTED = date(2027, 3, 1)


def quote(key: str, price: int, **over: object) -> Facts:
    given: dict[str, object] = {
        "key": key,
        "price_cents": price,
        "similar": 0,
        "works": 4,
        "place": "school",
        "starts_on": WANTED,
        "km": 12.0,
        "papers": 3,
        "order": 0,
        **over,
    }
    return Facts(**given)  # type: ignore[arg-type]


CHEAP = quote("cheap", 200000)
SCHOOLS = quote("schools", 240000, similar=7, km=4.0)
LATE = quote("late", 210000, starts_on=date(2027, 4, 15), papers=1)
ALL = [CHEAP, SCHOOLS, LATE]


def order(*wanted: str, among: list[Facts] | None = None) -> list[str]:
    return [str(r.key) for r in rank(among or ALL, list(wanted), WANTED)]


def test_what_matters_first_decides() -> None:
    assert order("price")[0] == "cheap"
    assert order("experience")[0] == "schools"
    assert order("distance")[0] == "schools"
    assert order("date")[-1] == "late"
    assert order("papers")[-1] == "late"


def test_the_second_choice_counts_less_than_the_first() -> None:
    close = [quote("a", 100000), quote("b", 101000, similar=7)]
    assert order("price", "experience", among=close) == ["b", "a"]
    far = [quote("a", 100000), quote("b", 250000, similar=1)]
    assert order("price", "experience", among=far) == ["a", "b"]


def test_a_new_company_is_never_put_aside() -> None:
    new = quote("new", 200000, works=0)
    other_works = quote("other", 200000, works=9)
    assert order("experience", among=[other_works, new]) == ["new", "other"]


def test_the_reason_speaks_of_what_the_client_chose() -> None:
    first, *_ = rank(ALL, ["experience", "price"], WANTED)
    assert first.reason == "7 écoles déjà faites, 20 % de plus que le moins cher"
    cheap = next(r for r in rank(ALL, ["price", "date", "distance"], WANTED) if r.key == "cheap")
    assert cheap.reason == "Le prix le plus bas, commence à la date voulue, à 12 km"
    late = next(r for r in rank(ALL, ["date", "papers"], WANTED) if r.key == "late")
    assert late.reason == "Commence 45 jours après la date voulue, 1 attestation sur 3 à jour"
    new = rank([quote("new", 1, works=0)], ["experience"], WANTED)[0]
    assert new.reason == "Nouvelle sur Pilao"


def test_the_first_one_sent_when_all_is_equal() -> None:
    same = [quote("second", 100, order=2), quote("first", 100, order=1)]
    assert order(among=same) == ["first", "second"]


def test_without_any_choice_everything_counts_the_same() -> None:
    assert order()[0] == "schools"


def test_the_bars_go_from_nothing_to_full() -> None:
    first = rank(ALL, ["price"], WANTED)[0]
    assert first.scores["price"] == 100
    assert all(0 <= v <= 100 for r in rank(ALL, [], None) for v in r.scores.values())


def test_a_company_learns_its_place_never_the_others() -> None:
    places = places_of(ALL, "schools", WANTED)
    assert places == [
        {"key": "price", "label": "Le prix", "place": 3, "among": 3},
        {"key": "experience", "label": "Les travaux similaires", "place": 1, "among": 3},
        {"key": "date", "label": "La date de début", "place": 1, "among": 3},
        {"key": "distance", "label": "La distance", "place": 1, "among": 3},
        {"key": "papers", "label": "Assurance et attestations", "place": 1, "among": 3},
    ]


def test_a_regular_work_is_compared_over_twelve_months() -> None:
    month = {"unit": "mois", "quantity": "1", "price_cents": 100000}
    windows = {"unit": "passage", "quantity": "2", "price_cents": 5000}
    assert over_a_year([month, windows], 110000, True) == 1210000
    assert over_a_year([{**month, "quantity": "12"}], 1200000, True) == 1200000
    assert over_a_year([{**month, "quantity": "24"}], 2400000, True) == 2400000
    assert over_a_year([month], 100000, False) == 100000
