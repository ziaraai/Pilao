"""What is settled before a memoir is written (ADR-108): facts, crossings, commitments, tables."""

from typing import Any

from app.domain.memoir_preparation import (
    Chapter,
    checked,
    facts_of,
    place_tables,
    told,
)
from app.domain.promises import Promise
from app.domain.zone_planning import zone_figures
from app.schemas.drafting import PreparationOut

CHAPTERS = [
    Chapter("a", "1. Moyens humains"),
    Chapter("b", "2. Méthodologie et planning"),
    Chapter("c", "3. Références"),
]
ZONES = [
    {
        "name": "Pharmacie",
        "start": "2027-02-08",
        "end": "2027-02-19",
        "surface_m2": 1240,
        "source": {"file": "CCTP.pdf", "page": 4},
    },
    {"name": "Hall", "surface_m2": 300, "source": {"file": "CCTP.pdf", "page": 5}},
]
DATA: dict[str, Any] = {
    "key_info": {
        "submission_deadline": {
            "value": "2027-01-15T12:00:00",
            "source": {"file": "RC.pdf", "page": 1},
        }
    },
    "watch_points": [
        {"text": "Pénalité de 100 € par jour", "source": {"file": "CCAP.pdf", "page": 7}}
    ],
    "zones": ZONES,
    "supports": [
        {
            "name": "Sol PVC",
            "forbidden": "disques verts",
            "source": {"file": "CCTP lot 9.pdf", "page": 12},
        }
    ],
}
REQUIREMENTS = [
    ("Trois passages par zone livrée", "CCTP.pdf", 6),
    ("Les réserves sont reprises sous 4 heures", "CCTP.pdf", 7),
]
TENDER = "Les réserves sont reprises sous 4 heures. Trois passages par zone livrée."


def prepare(raw: dict[str, Any], company: str = "", held: list[Promise] | None = None) -> Any:
    return checked(
        PreparationOut.model_validate(raw),
        facts_of(DATA, REQUIREMENTS, ["Nettoyage / Vitrerie"]),
        CHAPTERS,
        company,
        TENDER,
        held or [],
        {"team", "references"},
    )


def test_every_fact_has_its_reference_and_its_page() -> None:
    facts = facts_of(DATA, REQUIREMENTS, ["Nettoyage / Vitrerie"])
    lines = [f.line for f in facts]
    assert lines[0].startswith("[F1] ") and lines[0].endswith("(RC.pdf p. 1)")
    zone = next(line for line in lines if "Pharmacie" in line)
    assert "du 08/02/2027 au 19/02/2027" in zone and "1 240 m²" in zone and "CCTP.pdf p. 4" in zone
    support = next(line for line in lines if "Sol PVC" in line)
    assert "interdit : disques verts" in support and "CCTP lot 9.pdf p. 12" in support
    assert any("Trois passages par zone livrée (CCTP.pdf p. 6)" in line for line in lines)
    assert lines[-1].endswith("Ligne du fichier de prix : Nettoyage / Vitrerie")


def test_the_surfaces_and_the_days_are_counted_by_pilao() -> None:
    text = zone_figures(ZONES)
    assert "Total des surfaces des zones : 1 540 m² (2 zones)" in text
    # from Monday the 8th to Friday the 19th
    assert "Pharmacie : 10 jours ouvrés, soit 124 m² par jour" in text and "Hall" not in text
    assert "Hall" in zone_figures([ZONES[0], {"name": "Hall"}])  # its surface is not written
    assert zone_figures([]) == ""


def test_a_crossing_rests_on_facts_that_exist() -> None:
    facts = facts_of(DATA, REQUIREMENTS, [])
    zone = next(f.ref for f in facts if "Pharmacie" in f.text)
    passes = next(f.ref for f in facts if "Trois passages" in f.text)
    said = {
        "subject": "Trois passages",
        "kind": "contradiction",
        "facts": [passes, zone],
        "consequence": "Les passages ne tiennent pas dans les dates.",
        "action": "say",
        "text": "Nous plaçons les trois passages avant chaque livraison.",
        "chapter": 2,
    }
    out = prepare(
        {
            "crossings": [
                said,
                {**said, "facts": [passes, "F99"]},  # one of the two does not exist
                {**said, "facts": [passes]},  # nothing contradicts it
                {**said, "kind": "absent", "facts": [passes], "action": "ask", "chapter": None},
                "n'importe quoi",
            ]
        }
    )
    first, second = out["crossings"]
    assert [f["page"] for f in first["facts"]] == [6, 4] and first["chapter"] == "b"
    assert first["facts"][0]["text"] == "Trois passages par zone livrée"
    assert second["action"] == "ask" and second["chapter"] is None


def test_a_commitment_never_holds_a_figure_nobody_gave() -> None:
    held = [Promise.of("reprise des réserves", "4 heures")]
    out = prepare(
        {
            "commitments": [
                {
                    "text": "Reprise des réserves sous 4 heures",
                    "check": "Fiche signée par zone",
                    "chapter": 2,
                },
                {"text": "Un encadrant répond sous 30 minutes", "check": "Appel", "chapter": 1},
                {
                    "text": "Un agent absent est remplacé sous [À COMPLÉTER : délai de remplacement]",
                    "check": "Feuille de présence",
                    "chapter": 1,
                },
                {"text": "Reprise des réserves sous 4 heures", "check": "bis", "chapter": 1},
                {"text": "Une fiche de contrôle est signée par zone", "check": "Fiche"},
            ]
        },
        held=held,
    )
    kept = [(c["text"], c["state"], c["chapter"]) for c in out["commitments"]]
    assert kept == [
        ("Reprise des réserves sous 4 heures", "held", "b"),
        (
            "Un agent absent est remplacé sous [À COMPLÉTER : délai de remplacement]",
            "to_complete",
            "a",
        ),
    ]  # 30 minutes: nobody said it; the last one answers no chapter


def test_a_figure_of_the_company_is_kept_and_asked_when_it_is_no_promise_yet() -> None:
    raw = {"commitments": [{"text": "Réponse sous 2 heures", "check": "Appel", "chapter": 1}]}
    assert prepare(raw)["commitments"] == []
    [kept] = prepare(raw, company="Astreinte : réponse sous 2 heures")["commitments"]
    assert kept["state"] == "to_confirm"


def test_each_table_has_one_chapter() -> None:
    # the model says it, else the title of the chapter, else the first one
    assert place_tables(CHAPTERS, {"team": 2, "references": 9}, {"team", "references"}) == {
        "team": "b",
        "references": "c",
    }
    only = [Chapter("x", "Note libre")]
    assert place_tables(only, {}, {"references"}) == {"references": "x"}


def test_a_chapter_is_told_its_own_part_only() -> None:
    out = prepare(
        {
            "guiding_line": "Livrer chaque zone sans réserve",
            "key_messages": ["Une équipe stable"],
            "avoid": ["Les chiffres d'avant 2024"],
            "chapters": [{"chapter": 1, "angle": "Qui fait quoi, zone par zone"}],
            "commitments": [
                {"text": "Reprise des réserves sous 4 heures", "check": "Fiche", "chapter": 2}
            ],
            "tables": {"team": 1, "references": 3},
        }
    )
    means, method = told(out, CHAPTERS, "a"), told(out, CHAPTERS, "b")
    assert "Livrer chaque zone sans réserve" in means and "Livrer chaque zone" in method
    assert "Qui fait quoi, zone par zone" in means and "Qui fait quoi" not in method
    assert "Reprise des réserves sous 4 heures" in method.split("Engagements de ce chapitre")[1]
    # another chapter knows it is said, and where
    assert "Reprise des réserves sous 4 heures" in means.split("Engagements des autres")[1]
    # the team is written so that the Word can draw it (exports/memoir_charts.py)
    team = "- équipe de ce chantier (colonnes Poste, Nombre, Rôle sur ce chantier)"
    assert team in means.split("Tableaux de ce chapitre")[1].split("\n\n")[0]
    assert "références : chapitre « 3. Références »" in means
    assert told(None, CHAPTERS, "a") == "(aucune préparation)"
