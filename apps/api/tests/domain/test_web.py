"""What a search on the Internet gives (ADR-088): its text without links, and the sites."""

from typing import Any

from app.domain.web import Site, plain, sites, tidy


def cited(url: str, title: str = "Une page", **more: Any) -> dict[str, Any]:
    return {"type": "url_citation", "url_citation": {"url": url, "title": title, **more}}


def test_the_sites_named_in_the_text_come_first() -> None:
    text = "6 rue Richard ([ambassade](https://www.embassy.test/oran))."
    notes = [
        cited("https://annuaire.test/a", "Annuaire"),
        cited("https://www.embassy.test/oran", "Consulat d'Algérie"),
    ]
    assert sites(text, notes) == [
        Site("https://www.embassy.test/oran", "Consulat d'Algérie", "embassy.test"),
        Site("https://annuaire.test/a", "Annuaire", "annuaire.test"),
    ]


def test_a_site_is_given_once_and_four_at_most() -> None:
    notes = [cited(f"https://site{n}.test/") for n in range(6)]
    found = sites("", [notes[0], *notes])
    assert [s.host for s in found] == ["site0.test", "site1.test", "site2.test", "site3.test"]


def test_one_page_of_each_site() -> None:
    """Seen with the real service: three pages of the same ministry, and no other site."""
    notes = [cited(f"https://www.ville.test/{n}") for n in range(3)] + [cited("https://b.test/1")]
    found = sites("lue sur https://www.ville.test/2", notes)
    assert [s.url for s in found] == ["https://www.ville.test/2", "https://b.test/1"]


def test_only_a_public_page_is_a_site() -> None:
    for url in (
        "javascript:alert(1)",
        "ftp://files.test/a",
        "https://",
        "http://127.0.0.1/admin",
        "http://localhost:8000/",
        "https://user:secret@site.test/",
        "http://[bad",
        "",
    ):
        assert sites("", [cited(url)]) == [], url


def test_a_page_without_a_title_is_named_by_its_site() -> None:
    assert sites("", [cited("https://www.site.test/x", " ")])[0].title == "site.test"
    long = sites("", [cited("https://site.test/x", "mot " * 100)])[0].title
    assert len(long) <= 120


def test_what_the_provider_gives_otherwise_is_left_out() -> None:
    other = {
        "type": "web_search_citation",
        "web_search_citation": {"url": "https://site.test/", "title": None},
    }
    broken: list[Any] = [None, 3, {}, {"type": "file"}, {"type": "url_citation"}, other]
    assert sites("", broken) == [Site("https://site.test/", "site.test", "site.test")]
    assert sites("", None) == []
    assert sites("", {"a": 1}) == []


def test_the_text_is_said_without_links_nor_marks() -> None:
    text = (
        "**Adresse** : 6 rue Richard, 42000 Saint-Étienne "
        "([algerienomades.com](https://algerienomades.com/x)).\n\n\n"
        "- Tél. : 04 77 59 31 41 [1](https://b.test)\nVoir https://c.test/page.\n"
        "Fermé le [vendredi](https://b.test/(x)). [www.b.test](https://b.test)"
    )
    assert plain(text) == (
        "Adresse : 6 rue Richard, 42000 Saint-Étienne.\nTél. : 04 77 59 31 41\nVoir c.test.\n"
        "Fermé le vendredi."
    )


def test_a_long_text_stops_at_a_word() -> None:
    said = plain("mot " * 1000)
    assert len(said) <= 1500
    assert said.endswith("mot…")


def test_what_is_searched_holds_no_reference_of_pilao() -> None:
    assert tidy("adresse  du consulat\nr-1a2b3c4d à Saint-Étienne") == (
        "adresse du consulat à Saint-Étienne"
    )
