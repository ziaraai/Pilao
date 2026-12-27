"""The usual promises of a company, known from what a person says (US-1.8, ADR-099)."""

import pytest

from app.domain.essentials import usual_commitment


@pytest.mark.parametrize(
    ("said", "key"),
    [
        ("délai de reprise", "rework"),
        ("reprise d'une prestation mal faite", "rework"),
        ("Refaire un travail mal fait", "rework"),
        ("remplacement d'un absent", "replacement"),
        ("délai de remplacement", "replacement"),
        ("renfort", "reinforcement"),
        ("tri des déchets", "waste"),
        ("niveau de bruit", "noise"),
        # the same word, another subject: a promise of the company's own
        ("reprise du personnel", None),
        ("remplacement des filtres", None),
        ("collecte des déchets", None),
        ("bruit des machines", None),
        ("Astreinte", None),
    ],
)
def test_a_usual_promise_is_known_by_all_its_words(said: str, key: str | None) -> None:
    assert usual_commitment(said) == key
