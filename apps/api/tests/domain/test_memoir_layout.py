"""How the memoir is laid out: our own looks, chosen by the company (ADR-108)."""

from app.domain.memoir_layout import Layout, layout_for, pages


def test_a_page_limit_proposes_the_compact_look() -> None:
    assert layout_for(None, None, None) == Layout("bandeau")
    assert layout_for(None, None, 20) == Layout("compact")
    # the last choice of the company, unless the RC limits the pages
    last = {"template": "sobre", "cover": True, "contents": False, "requirements": True}
    assert layout_for(None, last, None) == Layout("sobre", contents=False)
    assert layout_for(None, last, 20) == Layout("compact")
    # chosen for this memoir: nothing is proposed any more
    own = {"template": "moderne", "cover": False, "contents": True, "requirements": False}
    assert layout_for(own, last, 20) == Layout("moderne", cover=False, requirements=False)
    assert layout_for({"template": "autre"}, None, None) == Layout("bandeau")


def test_the_compact_look_holds_more_words_on_a_page() -> None:
    assert pages(0, "bandeau") is None
    assert pages(5_000, "bandeau") == 10
    assert pages(5_000, "compact") == 8
    # the font the RC imposes is the same in every look: what is left is the margins
    assert pages(5_000, "bandeau", 12) == 14
    assert pages(5_000, "compact", 12) == 12


def test_a_chapter_that_opens_a_page_leaves_the_end_of_the_last_one_empty() -> None:
    assert pages(5_000, "bandeau", chapters=6) == 12
    assert pages(5_000, "compact", chapters=6) == 8  # they follow one another
