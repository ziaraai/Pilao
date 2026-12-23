"""The points of an analysis a company can comment (ADR-068): read, replace, set aside, undo."""

import copy
from typing import Any, get_args

import pytest

from app.domain.analysis_points import (
    POINTS,
    Moved,
    apply,
    label_of,
    named,
    read,
    undo,
    words_of,
    wrap,
)
from app.services.assistant.arguments import PointKey

SRC = {"file": "RC.pdf", "page": 6, "dce_file_id": "f"}


def sheet() -> dict[str, Any]:
    return {
        "key_info": {
            "buyer_name": {"value": "Ville de Lyon", "source": SRC},
            "title": None,
            "procedure": None,
            "estimated_amount_eur_ht": {"value": 120000.0, "source": SRC},
            "framework_amounts": None,
            "duration": None,
            "submission_deadline": None,
            "submission_platform": None,
            "lots": [{"number": "1", "title": "Toiture", "source": SRC}],
        },
        "site_visit": {"mandatory": True, "dates": ["2026-12-20"], "details": None, "source": SRC},
        "questions_deadline": None,
        "award_criteria": [{"name": "Prix", "weight_pct": 40.0, "subcriteria": [], "source": SRC}],
        "memoir_requirements": {"imposed_outline": [], "source": None},
        "required_documents": [
            {"name": "Qualibat 2111", "phase": "candidature", "source": SRC},
            {"name": "Kbis", "phase": "candidature", "source": SRC},
        ],
        "requirements": [
            {"ref": "CCTP-1", "text": "Bureaux avant 8h", "source": SRC},
            {"ref": "CCTP-2", "text": "Vitrerie", "source": SRC},
            {"ref": "CCTP-3", "text": "Couverture zinc", "source": SRC},
        ],
        "watch_points": [
            {"text": "Visite obligatoire sous peine de rejet", "title": "Visite", "source": SRC},
            {"text": "Pénalités de 100 € par jour", "title": None, "source": SRC},
        ],
    }


def test_each_point_is_read_where_the_sheet_keeps_it() -> None:
    data = sheet()
    assert read(data, "buyer_name", None) == {"value": "Ville de Lyon", "source": SRC}
    assert read(data, "site_visit", None) == data["site_visit"]
    assert read(data, "amount", None) == {
        "estimated_amount_eur_ht": {"value": 120000.0, "source": SRC},
        "framework_amounts": None,
    }
    assert read(data, "requirements", "CCTP-2") == data["requirements"][1]
    assert read(data, "required_documents", "Kbis") == data["required_documents"][1]
    assert read(data, "required_documents", None) == data["required_documents"]
    assert read(data, "watch_points", "Pénalités de 100 € par jour")["title"] is None
    with pytest.raises(KeyError):
        read(data, "requirements", "CCTP-9")  # gone since: another comment set it aside
    with pytest.raises(KeyError):
        read(data, "unknown", None)


def test_a_point_is_replaced_then_put_back() -> None:
    data = sheet()
    visit = {"mandatory": False, "dates": [], "details": "Lot 1 seulement", "source": SRC}
    new, change = apply(data, "site_visit", None, visit)
    assert data == sheet()  # the sheet given is never touched
    assert new["site_visit"] == visit
    assert undo(new, "site_visit", change) == data


def test_an_item_keeps_its_place() -> None:
    data = sheet()
    fixed = {"ref": "CCTP-2", "text": "Vitrerie deux fois par an", "source": SRC}
    new, change = apply(data, "requirements", "CCTP-2", fixed)
    assert [r["text"] for r in new["requirements"]][1] == "Vitrerie deux fois par an"
    assert undo(new, "requirements", change) == data


def test_an_item_set_aside_comes_back_at_its_place() -> None:
    data = sheet()
    new, change = apply(data, "requirements", "CCTP-2", None)
    assert [r["ref"] for r in new["requirements"]] == ["CCTP-1", "CCTP-3"]
    assert undo(new, "requirements", change) == data


def test_the_visit_set_aside_is_empty_not_gone() -> None:
    new, change = apply(sheet(), "site_visit", None, None)
    assert new["site_visit"] == {"mandatory": None, "dates": [], "details": None, "source": None}
    assert undo(new, "site_visit", change) == sheet()


def test_something_missing_is_added_then_removed() -> None:
    data = sheet()
    clause = {"text": "Reprise du personnel", "title": None, "severity": "warning", "source": SRC}
    new, change = apply(data, "watch_points", None, clause)
    assert new["watch_points"][-1] == clause
    assert undo(new, "watch_points", change) == data


def test_undo_never_erases_a_later_correction() -> None:
    first, change = apply(sheet(), "site_visit", None, {"mandatory": False, "source": None})
    second, _ = apply(first, "site_visit", None, {"mandatory": True, "source": SRC})
    with pytest.raises(Moved):
        undo(second, "site_visit", change)
    fixed, change = apply(sheet(), "watch_points", "Pénalités de 100 € par jour", {"text": "a"})
    gone, _ = apply(fixed, "watch_points", "a", None)
    with pytest.raises(Moved):
        undo(gone, "watch_points", change)


def test_what_the_model_gives_goes_through_the_analysis_schema() -> None:
    assert wrap("duration", None, {"value": "1 an"}) == {
        "key_info": {"duration": {"value": "1 an"}}
    }
    assert wrap("site_visit", None, {"mandatory": False}) == {"site_visit": {"mandatory": False}}
    assert wrap("watch_points", None, {"text": "x"}) == {"watch_points": [{"text": "x"}]}
    assert wrap("requirements", "CCTP-1", {"text": "x"}) == {"requirements": [{"text": "x"}]}
    assert wrap("required_documents", None, [{"name": "x"}]) == {
        "required_documents": [{"name": "x"}]
    }
    assert wrap("amount", None, {"estimated_amount_eur_ht": {"value": 5}}) == {
        "key_info": {"estimated_amount_eur_ht": {"value": 5}}
    }


def test_labels_people_read() -> None:
    data = sheet()
    assert label_of(data, "site_visit", None) == "Visite"
    assert label_of(data, "requirements", "CCTP-1") == "CCTP-1 · Bureaux avant 8h"
    assert label_of(data, "watch_points", "Visite obligatoire sous peine de rejet") == "Visite"
    assert label_of(data, "watch_points", None) == "Point oublié"
    assert label_of(data, "required_documents", "Kbis") == "Kbis"
    assert label_of(data, "required_documents", None) == "Pièces à fournir"
    assert label_of(data, "all", None) == "Toute l'analyse"
    assert all(p.label for p in POINTS.values())


def test_the_words_that_find_the_pages() -> None:
    words = words_of("site_visit", "La visite ne concerne que le lot Toiture !", None)
    assert {"visite", "toiture"} <= words
    assert not words & {"la", "ne", "que", "le"}  # short words say nothing
    old = copy.deepcopy(sheet()["requirements"][2])
    assert "zinc" in words_of("requirements", "pas pour nous", old)


@pytest.mark.parametrize(
    ("words", "found"),
    [
        ("Vitrerie (CCTP.pdf, page 2)", [("requirements", "CCTP-2")]),
        ("CCTP-3", [("requirements", "CCTP-3")]),
        ("l'exigence sur les bureaux avant 8 h", [("requirements", "CCTP-1")]),
        ("Kbis", [("required_documents", "Kbis")]),
        ("le certificat Qualibat", [("required_documents", "Qualibat 2111")]),
        (
            "bloquant : Visite : Visite obligatoire sous peine de rejet (RC.pdf, page 6)",
            [("watch_points", "Visite obligatoire sous peine de rejet")],
        ),
        ("les pénalités", [("watch_points", "Pénalités de 100 € par jour")]),
        ("la visite", [("site_visit", None)]),
        ("la date limite", [("submission_deadline", None)]),
        ("les lots", [("lots", None)]),
        ("les critères", [("award_criteria", None)]),
        ("la fibre optique", []),
        ("", []),
    ],
)
def test_an_element_is_named_by_words(words: str, found: list[tuple[str, str | None]]) -> None:
    assert named(sheet(), words) == found


def test_an_element_is_named_inside_one_rubric() -> None:
    visit = [("watch_points", "Visite obligatoire sous peine de rejet")]
    assert named(sheet(), "la visite", "watch_points") == visit
    assert named(sheet(), "la visite", "requirements") == []


def test_two_elements_as_close_are_both_named() -> None:
    data = sheet()
    data["requirements"].append({"ref": "CCTP-4", "text": "Bureaux du soir", "source": SRC})
    assert named(data, "les bureaux") == [("requirements", "CCTP-1"), ("requirements", "CCTP-4")]


def test_the_assistant_knows_each_point() -> None:
    assert set(get_args(PointKey)) == set(POINTS)
