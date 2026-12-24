"""The passages of a chapter: only the one named changes (ADR-078)."""

import pytest

from app.domain.passages import Edit, Piece, locate, passages, revert, rewrite

CHAPTER = """## 1. Moyens

Nous intervenons à 7 h.
Deux agents sont présents.

### Équipe

- Une cheffe d'équipe
- [À COMPLÉTER : nombre d'agents] agents

| Zone | Fréquence |
|---|---|
| Hall | 5 fois |

Le reste suit."""


def edit(n: int, action: str, text: str = "") -> Edit:
    return Edit(passages(CHAPTER)[n].text, n, action, text)  # type: ignore[arg-type]


def test_a_chapter_is_cut_as_it_is_read() -> None:
    found = passages(CHAPTER)
    assert [p.shape for p in found] == [
        "title",
        "paragraph",
        "heading",
        "item",
        "item",
        "table",
        "paragraph",
    ]
    assert found[1].text == "Nous intervenons à 7 h.\nDeux agents sont présents."
    assert found[5].text.endswith("| Hall | 5 fois |")
    assert all(CHAPTER[p.start : p.end] == p.text for p in found)
    assert passages("") == [] and passages("**Gras** au début")[0].shape == "paragraph"


def test_only_the_passage_changes_in_its_own_form() -> None:
    out = rewrite(
        CHAPTER, [edit(4, "replace", "12 agents formés"), edit(2, "replace", "Notre équipe")]
    )
    assert out is not None
    text, pieces = out
    assert text == CHAPTER.replace(
        "- [À COMPLÉTER : nombre d'agents] agents", "- 12 agents formés"
    ).replace("### Équipe", "### Notre équipe")
    assert pieces == [
        Piece("### Équipe", "### Notre équipe"),
        Piece("- [À COMPLÉTER : nombre d'agents] agents", "- 12 agents formés"),
    ]


def test_a_passage_is_added_or_removed() -> None:
    out = rewrite(CHAPTER, [edit(4, "add_after", "Une laveuse"), edit(1, "remove")])
    assert out is not None
    assert "agents] agents\n- Une laveuse\n\n| Zone" in out[0]
    assert out[0].startswith("## 1. Moyens\n\n### Équipe")
    after = rewrite(CHAPTER, [edit(6, "add_after", "Un contrôle a lieu chaque mois.")])
    assert after is not None and after[0].endswith(
        "Le reste suit.\n\nUn contrôle a lieu chaque mois."
    )


def test_the_title_and_an_empty_change_are_left() -> None:
    same = [
        edit(0, "replace", "Autre titre"),
        edit(6, "replace", "Le reste suit."),
        edit(3, "replace", "  "),
    ]
    assert rewrite(CHAPTER, same) == (CHAPTER, [])


def test_a_passage_is_found_again_where_it_went() -> None:
    moved = "## 1. Moyens\n\nUn ajout.\n\n" + CHAPTER.split("\n\n", 1)[1]
    out = rewrite(moved, [edit(6, "replace", "Fin.")])
    assert out is not None and out[0].endswith("Fin.") and "Un ajout." in out[0]
    assert rewrite("## 1. Moyens\n\nTout est neuf.", [edit(6, "replace", "Fin.")]) is None
    twice = passages("A.\n\nB.\n\nA.")
    assert (locate(twice, "A.", 2), locate(twice, "A.", 1)) == (2, None)


@pytest.mark.parametrize("action", ["replace", "add_after"])
def test_a_change_is_taken_back_even_after_another_one(action: str) -> None:
    out = rewrite(CHAPTER, [edit(6, action, "Fin du chapitre.")])
    assert out is not None
    text, pieces = out
    assert revert(text, pieces) == CHAPTER
    later = text.replace("7 h", "6 h")
    assert revert(later, pieces) == CHAPTER.replace("7 h", "6 h")
    assert revert(text.replace("Fin du", "La fin du"), pieces) is None  # changed since


def test_a_removed_passage_has_no_place_to_come_back_to() -> None:
    out = rewrite(CHAPTER, [edit(6, "remove")])
    assert out is not None and revert(*out) is None
