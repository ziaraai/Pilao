"""The memoir in Word: the looks, the planning in bars, the team (ADR-108)."""

import io
from dataclasses import replace
from datetime import datetime
from typing import Any

import pytest
from docx import Document
from docx.shared import Cm, Pt

from app.domain.memoir_layout import TEMPLATES, Layout
from app.exports.memoir_docx import Chapter, MemoirExportData, RequirementRow, build_memoir

PLANNING = """## 2. Planning

### Planning par zone

| Zone | Début | Fin | Jours ouvrés | Surface |
|---|---|---|---|---|
| Hall | 04/01/2027 | 15/01/2027 | 10 | 120 m² |
| Pharmacie | 18/01/2027 | 05/02/2027 | 15 | [À COMPLÉTER : surface] |

### Nos engagements

- Rappeler sous 2 heures."""
TEAM = """## 1. Moyens

| Poste | Nombre | Missions |
|---|---|---|
| Chef d'équipe | 1 | Contrôle chaque zone |
| Agent de nettoyage | 4 | Nettoyage de fin de chantier |
| Agent remplaçant | 2 | Remplace un absent sous 24 h |"""
DATA = MemoirExportData(
    company="Exemple Propreté",
    tender_title="Nettoyage de fin de chantier",
    buyer="Centre hospitalier d'Exemple",
    reference="2027-01",
    lot="Lot 15 : Nettoyage",
    version=3,
    exported_at=datetime(2026, 12, 30),
    chapters=[Chapter("1. Moyens", TEAM), Chapter("2. Planning", PLANNING)],
    requirements=[RequirementRow("CCTP-1", "Dépoussiérage", "1. Moyens")],
    company_lines=["12 rue des Lilas, 69003 Lyon"],
)


def word(**changes: Any) -> Any:
    return Document(io.BytesIO(build_memoir(replace(DATA, **changes)).to_bytes()))


def texts(doc: Any) -> list[str]:
    cells = [c.text for t in doc.tables for r in t.rows for c in r.cells]
    return [p.text for p in doc.paragraphs] + cells


@pytest.mark.parametrize("template", TEMPLATES)
def test_every_look_says_the_same_thing(template: Any) -> None:
    said = "\n".join(texts(word(layout=Layout(template))))
    for words in (
        "MÉMOIRE TECHNIQUE",
        "Nettoyage de fin de chantier",
        "Centre hospitalier d'Exemple",
        "Lot 15 : Nettoyage",
        "30 décembre 2026",
        "Exemple Propreté",
        "12 rue des Lilas, 69003 Lyon",
        "Sommaire",
        "Dépoussiérage",
    ):
        assert words in said, words
    assert "Version" not in said  # the buyer has nothing to do with our drafts


def test_the_cover_the_contents_and_the_requirements_can_be_left_out() -> None:
    bare = word(layout=Layout("sobre", cover=False, contents=False, requirements=False))
    said = "\n".join(texts(bare))
    assert "MÉMOIRE TECHNIQUE" not in said and "Sommaire" not in said
    assert "Dépoussiérage" not in said and bare.paragraphs[0].text == "1. Moyens"
    assert not bare.sections[0].different_first_page_header_footer  # no cover: a header at once
    kept = word(layout=Layout("sobre", requirements=False))
    assert "Correspondance" not in "\n".join(texts(kept))


def test_the_compact_look_saves_pages() -> None:
    breaks = {t: word(layout=Layout(t)).element.xml.count('w:type="page"') for t in TEMPLATES}
    assert breaks["compact"] < breaks["bandeau"]
    compact = word(layout=Layout("compact"))
    assert compact.styles["Normal"].font.size == Pt(10)
    assert compact.sections[0].left_margin < Cm(2)
    imposed = word(layout=Layout("compact"), font="Times New Roman", font_size=12)
    assert imposed.styles["Normal"].font.size == Pt(12)  # the RC wins


def test_the_planning_is_drawn_in_bars() -> None:
    doc = word()
    plan = next(t for t in doc.tables if t.rows[-1].cells[0].text.startswith("Pharmacie"))
    head = [c.text for c in plan.rows[0].cells]
    assert "janv. 2027" in head and "févr. 2027" in head
    assert "04/01 au 15/01/2027" in plan.rows[2].cells[1].text  # what the text says, once
    fills = [
        ["w:fill" in c._tc.xml.split("</w:tcPr>")[0] and c.text == "" for c in row.cells][-5:]
        for row in plan.rows[2:]
    ]
    assert fills == [[True, True, False, False, False], [False, False, True, True, True]]
    # a missing surface stays in yellow
    assert "[À COMPLÉTER : surface]" in plan.rows[3].cells[0].text
    assert build_memoir(DATA).to_complete == ["surface"]


def test_a_planning_changed_by_hand_stays_a_table() -> None:
    by_hand = PLANNING.replace("04/01/2027", "début janvier")
    doc = word(chapters=[Chapter("2. Planning", by_hand)])
    plan = next(t for t in doc.tables if t.rows[-1].cells[0].text == "Pharmacie")
    assert [c.text for c in plan.rows[0].cells][:3] == ["Zone", "Début", "Fin"]


def test_the_team_is_drawn_above_its_table() -> None:
    doc = word()
    chart = next(t for t in doc.tables if t.rows[0].cells[0].text.startswith("Chef d'équipe"))
    assert [c.text for c in chart.rows[-1].cells if c.text] == [
        "Agent de nettoyage\n4 personnes",
        "Agent remplaçant\n2 personnes",
    ]
    table = next(t for t in doc.tables if t.rows[0].cells[0].text == "Poste")
    assert len(table.rows) == 4  # the table is still there, with what each one does


@pytest.mark.parametrize(
    "rows",
    [
        "| Agent | 4 | x |",  # nobody leads
        "| Chef d'équipe | 1 | x |\n| Agent | selon le besoin | x |",  # no number
        "| Chef d'équipe | 1 | x |\n| Agent | [À COMPLÉTER : nombre] | x |",
    ],
)
def test_no_team_is_drawn_from_a_table_that_does_not_say_it(rows: str) -> None:
    text = f"## 1. Moyens\n\n| Poste | Nombre | Missions |\n|---|---|---|\n{rows}"
    doc = word(chapters=[Chapter("1. Moyens", text)], layout=Layout("sobre", cover=False))
    assert [t.rows[0].cells[0].text for t in doc.tables][:1] == ["Poste"]


def test_a_column_of_numbers_leaves_its_room_to_the_words() -> None:
    table = next(t for t in word().tables if t.rows[0].cells[0].text == "Poste")
    post, count, does = (c.width for c in table.rows[0].cells)
    assert count < post < does and count >= Cm(1.4)
    assert abs(post + count + does - Cm(21 - 2 * 2.2)) < Cm(0.1)


@pytest.mark.parametrize("start", ["Zone", "Chef d'équipe"])
def test_a_drawing_is_never_cut_by_a_page(start: str) -> None:
    drawn = next(t for t in word().tables if t.rows[0].cells[0].text.startswith(start))
    kept = [r.cells[0].paragraphs[0].paragraph_format.keep_with_next for r in drawn.rows]
    assert kept == [True] * (len(drawn.rows) - 1) + [None]


def test_the_compact_look_numbers_its_first_page() -> None:
    assert not word(layout=Layout("compact")).sections[0].different_first_page_header_footer
    assert word(layout=Layout("moderne")).sections[0].different_first_page_header_footer
