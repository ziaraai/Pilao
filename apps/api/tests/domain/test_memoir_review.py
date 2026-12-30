"""What a reader who did not write the memoir finds in it, checked by rules (ADR-108)."""

from typing import Any

from app.domain.memoir_review import Text, checked, grid, repeats, to_correct
from app.schemas.drafting import ReviewOut

TEAM = "| Poste | Nombre |\n|---|---|\n| Chef d'équipe | 1 |\n| Agent | 4 |"
MEANS = Text(
    "a",
    "1. Moyens",
    "## 1. Moyens\n\nNous affectons **4 agents** au chantier de la pharmacie.\n\n"
    f"{TEAM}\n\nNotre société place la qualité au cœur de ses préoccupations.",
)
METHOD = Text(
    "b",
    "2. Méthodologie",
    f"## 2. Méthodologie\n\nLes 16 agents interviennent zone par zone.\n\n{TEAM}\n\n"
    "- Chaque zone livrée est contrôlée puis signée par le chef d'équipe.",
)
TEXTS = [MEANS, METHOD]


def review(**raw: Any) -> Any:
    return checked(ReviewOut.model_validate(raw), TEXTS, ["Moyens humains", "Méthodologie"])


def test_a_table_shown_twice_is_found_by_rules() -> None:
    [found] = repeats(TEXTS)
    assert found["kind"] == "repeated" and found["quotes"][0]["section_id"] == "b"
    assert found["quotes"][0]["text"].startswith("| Poste | Nombre |")
    assert "« 1. Moyens »" in found["text"] and "« 1. Moyens »" in found["fix"]
    changed = TEAM.replace("Poste", "Contrôle").replace("Agent", "Sols").replace("Chef", "Vitres")
    assert repeats([MEANS, Text("c", "3", f"## 3\n\n{changed}")]) == []


def test_a_sentence_written_twice_is_found_by_rules() -> None:
    twice = "Chaque zone livrée est contrôlée puis signée par le chef d'équipe."
    other = Text("c", "3. Qualité", f"## 3. Qualité\n\n{twice} Nous gardons la fiche.")
    [found] = repeats([METHOD, other])
    assert found["quotes"] == [{"section_id": "c", "text": twice}]
    short = Text("d", "4", "## 4\n\nVoir le chapitre 1.")
    assert repeats([short, Text("e", "5", "## 5\n\nVoir le chapitre 1.")]) == []


def test_a_finding_needs_the_words_of_the_memoir() -> None:
    out = review(
        findings=[
            {
                "kind": "generic",
                "quotes": ["Notre société place la qualité au cœur de ses préoccupations."],
                "text": "Vrai pour tout le monde.",
                "fix": "Retirer la phrase.",
            },
            {"kind": "generic", "quotes": ["Phrase que le mémoire ne contient pas du tout."]},
            {
                "kind": "contradiction",
                # the marks of the text are not its words
                "quotes": ["Nous affectons 4 agents au chantier", "Les 16 agents interviennent"],
                "text": "4 agents, puis 16.",
            },
            {"kind": "contradiction", "quotes": ["Nous affectons 4 agents au chantier"]},
            {"kind": "autre", "quotes": ["Les 16 agents interviennent"]},
        ]
    )
    assert [f["kind"] for f in out["findings"]] == ["generic", "contradiction"]
    left = to_correct(out["findings"], TEXTS)
    kinds = [(f["kind"], [q["section_id"] for q in f["quotes"]]) for f in left]
    # what is surely wrong comes first, and the rules find the table by themselves
    assert kinds == [("contradiction", ["a", "b"]), ("repeated", ["b"]), ("generic", ["a"])]


def test_the_grid_is_what_the_buyer_scores_of_the_memoir() -> None:
    price = {"name": "Prix", "weight_pct": 40}
    technical = {
        "name": "Valeur technique",
        "weight_pct": 60,
        "subcriteria": [{"name": "Moyens humains", "weight_pct": 35}, {"name": "Planning"}],
    }
    assert grid([price, technical]) == ["Moyens humains (35 %)", "Planning"]
    assert grid([price]) == ["Valeur technique"]


def test_a_score_is_kept_with_its_proof_only() -> None:
    out = review(
        scores=[
            {
                "criterion": 1,
                "score": 6.4,
                "quote": "Nous affectons 4 agents au chantier de la pharmacie.",
                "why": "L'équipe est donnée, pas son planning.",
                "improve": "Dire qui remplace un absent.",
            },
            {"criterion": 2, "score": 14, "quote": "Une phrase inventée par le correcteur."},
            {"criterion": 7, "score": 5},
        ]
    )
    first, second = out["scores"]
    assert (first["criterion"], first["score"], first["section_id"]) == ("Moyens humains", 6.5, "a")
    assert (second["criterion"], second["score"], second["quote"]) == ("Méthodologie", None, None)


def test_a_finding_goes_when_its_words_are_gone() -> None:
    out = review(
        findings=[
            {
                "kind": "generic",
                "quotes": ["Notre société place la qualité au cœur de ses préoccupations."],
            }
        ]
    )
    seen = to_correct(out["findings"], TEXTS)
    generic = next(f for f in seen if f["kind"] == "generic")
    assert generic["quotes"][0]["place"] == 3  # the passage to correct, as the page counts them
    assert generic["quotes"][0]["passage"].startswith("Notre société")
    corrected = Text("a", MEANS.title, MEANS.markdown.replace("Notre société place", "Nous"))
    assert [f["kind"] for f in to_correct(out["findings"], [corrected, METHOD])] == ["repeated"]
