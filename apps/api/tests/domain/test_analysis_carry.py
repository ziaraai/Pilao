"""A comment follows its point into the next analysis (ADR-074): which line, and what differs."""

from typing import Any

from app.domain import analysis_carry as carry


def req(text: str, ref: str = "CCTP-1") -> dict[str, Any]:
    return {"ref": ref, "text": text, "source": {"file": "CCTP.pdf", "page": 1}}


OFFICES = "Nettoyage quotidien des bureaux avant 8h"
TOILETS = "Nettoyage quotidien des sanitaires avant 8h"


def test_the_same_line_in_other_words_is_recognised() -> None:
    assert carry.likeness(OFFICES, OFFICES) == 1
    assert carry.likeness("ouvert à 8 heures", "Ouverts à 8h00") == 1
    assert carry.likeness(OFFICES, "Nettoyage des bureaux, quotidien, avant 8 h 00") == 1
    assert carry.likeness(OFFICES, "Pénalités de retard") == 0
    assert carry.likeness("", OFFICES) == 0


def test_a_line_is_found_by_its_text_never_by_a_neighbour() -> None:
    rows = [req(TOILETS), req("Vitrerie"), req("Nettoyage quotidien des bureaux, avant 8 h")]
    assert carry.find(rows, "requirements", [req(OFFICES)], [req(TOILETS)]) == 2
    # gone from the new sheet: the toilets are not the offices, however close the words are
    assert carry.find(rows[:2], "requirements", [req(OFFICES)], [req(TOILETS)]) is None
    assert carry.find(rows[:2], "requirements", [req(OFFICES)], []) is None
    assert carry.find(rows, "requirements", [], []) is None
    # with a few more words, it is still the same line
    more = [req("Nettoyage quotidien des bureaux et des couloirs avant 8h, du lundi au vendredi")]
    assert carry.find(more, "requirements", [req(OFFICES)], [req(TOILETS)]) == 0
    # the analysis says it left the line out: only the very same words belie it
    assert carry.find(more, "requirements", [req(OFFICES)], [], named="") is None
    assert carry.find([req(OFFICES)], "requirements", [req(OFFICES)], [], named="") == 0


def test_a_document_is_not_taken_for_a_more_precise_one() -> None:
    docs = [{"name": "Attestation d'assurance"}]
    ten_years = {"name": "Attestation d'assurance décennale"}
    others = [{"name": "Attestation d'assurance"}]
    assert carry.find(docs, "required_documents", [ten_years], others) is None
    assert carry.find(docs, "required_documents", [ten_years], []) is None


def test_the_line_named_by_the_analysis_comes_first() -> None:
    reworded = "Les bureaux sont faits chaque matin"
    rows = [req(TOILETS), req(reworded)]
    about = [req(OFFICES)]
    assert carry.find(rows, "requirements", about, [req(TOILETS)]) is None
    assert carry.find(rows, "requirements", about, [req(TOILETS)], named=reworded) == 1
    # it names a line that is clearly another one of the first sheet: not followed
    assert (
        carry.find([req("Vitrerie")], "requirements", about, [req("Vitrerie")], named="Vitrerie")
        is None
    )
    assert carry.find(rows, "requirements", about, [], named="pas dans la fiche") is None


def test_two_readings_are_the_same_wherever_they_are_written() -> None:
    visit = {"mandatory": False, "dates": [], "details": "Lot 1 seulement", "source": {"file": "a"}}
    assert carry.same(visit, {**visit, "details": "lot 1, seulement", "source": None})
    assert not carry.same(visit, {**visit, "mandatory": True})
    noon = {"value": "2026-12-15T12:00:00+01:00", "source": None}
    assert carry.same(noon, {"value": "2026-12-15T12:00:00", "source": None})
    assert carry.same(noon, {"value": "2026-12-15T11:00:00+00:00", "source": None})
    assert not carry.same(noon, {"value": "2026-12-22T12:00:00+01:00", "source": None})


def test_a_rubric_says_something_or_nothing() -> None:
    empty = {"mandatory": None, "dates": [], "details": None, "source": None}
    assert carry.says_nothing("site_visit", empty)
    assert not carry.says_nothing("site_visit", {**empty, "mandatory": True})
    assert not carry.says_nothing("site_visit", {**empty, "mandatory": False})
    assert carry.says_nothing("lots", []) and carry.says_nothing("duration", None)


def test_the_pages_cited_are_moved_to_the_dce_of_today() -> None:
    a, b = {"file": "RC.pdf", "page": 1}, {"file": "RC.pdf", "page": 2}
    value = [{"name": "Prix", "source": a}, {"name": "Technique", "source": b}]
    assert carry.sources_of(value) == [a, b]
    moved = carry.recite(value, {id(a): {"file": "RC2.pdf", "page": 3}, id(b): None})
    assert moved == [
        {"name": "Prix", "source": {"file": "RC2.pdf", "page": 3}},
        {"name": "Technique", "source": None},
    ]
    assert carry.unsourced(value)[0] == {"name": "Prix", "source": None}
    assert value[0]["source"] is a


def test_a_number_is_never_given_twice() -> None:
    assert carry.next_ref([req("a", "CCTP-1"), req("b", "CCTP-7")], {"CCTP-9"}) == "CCTP-10"
    assert carry.next_ref([], set()) == "CCTP-1"
