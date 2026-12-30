"""A promise of the profile is accepted once: the memoir doesn't ask to validate it again."""

import pytest

from app.domain.essentials import USUAL_COMMITMENTS as USUAL
from app.domain.promises import Promise, already_promised, same_promise

REWORK = Promise("24 heures", USUAL["rework"].about)
REPLACEMENT = Promise("4 heures", USUAL["replacement"].about)
WASTE = Promise("80 % des déchets", USUAL["waste"].about)
OWN = Promise.of("Délai d'intervention en urgence", "2 heures")


@pytest.mark.parametrize(
    ("sentence", "kept"),
    [
        ("Nous reprenons sous 24 heures toute prestation mal faite.", True),
        ("Toute reprise est faite sous 24 h.", True),
        ("Une prestation non conforme est refaite en 24 heures.", True),
        ("Un agent absent est remplacé sous 4 heures.", True),
        ("Nous garantissons la reprise sous 24 heures et le remplacement sous 4 heures.", True),
        ("Nous nous engageons à valoriser 80 % des déchets.", True),
        ("En urgence, nous intervenons sous 2 heures.", True),
        # another figure, or the same figure for something else: still to be read
        ("Nous reprenons sous 12 heures toute prestation mal faite.", False),
        ("Nous livrons les produits sous 24 heures.", False),
        ("Nous reprenons sous 24 heures et livrons sous 48 heures.", False),
        ("Nous intervenons sous 2 heures.", False),
        ("Nous nous engageons à la qualité.", False),
    ],
)
def test_a_sentence_that_repeats_a_promise(sentence: str, kept: bool) -> None:
    assert already_promised(sentence, [REWORK, REPLACEMENT, WASTE, OWN]) is kept


def test_a_promise_without_a_figure_is_found_by_its_words() -> None:
    held = [Promise.of("Bruit", "Aucun travail bruyant avant 7 heures du matin")]
    assert already_promised("Nous garantissons aucun travail bruyant avant 7 heures.", held)
    held = [Promise.of("Produits", "Produits écolabellisés uniquement")]
    said = "Nous nous engageons à utiliser des produits écolabellisés uniquement."
    assert already_promised(said, held)
    assert not already_promised("Nous nous engageons à doser les produits.", held)


@pytest.mark.parametrize(
    ("one", "other", "same"),
    [
        ("Nous nous engageons à intervenir sous 2 heures.", "Intervention sous 2 h", True),
        ("Chaque zone est contrôlée 2 fois.", "2 contrôles par zone livrée", False),  # 2 what?
        ("Un encadrant répond sous 2 heures.", "Nous intervenons sous 2 heures.", False),
        ("Nous intervenons sous 2 heures.", "Nous intervenons sous 4 heures.", False),
        ("Nous intervenons vite.", "Nous intervenons vite.", False),  # no figure to hold
    ],
)
def test_the_same_promise_in_other_words(one: str, other: str, same: bool) -> None:
    assert same_promise(one, other) is same and same_promise(other, one) is same


def test_a_sentence_accepted_holds_for_its_other_wordings() -> None:
    held = [Promise.said("Nous nous engageons à intervenir sous 2 heures.")]
    assert already_promised("Intervention sous 2 h en cas d'urgence", held)
    assert not already_promised("Intervention sous 2 h, remplacement sous 4 h", held)
    assert not already_promised("Un encadrant répond sous 2 heures.", held)
