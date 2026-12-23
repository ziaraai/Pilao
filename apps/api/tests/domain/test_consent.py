import pytest

from app.domain.consent import agrees
from app.domain.live import TONGUES

YES = {
    "fr": "Oui, vas-y.",
    "ar": "إيه، ابعثه",
    "en": "Yes, send it",
    "es": "Sí, adelante",
    "pt": "Sim, pode",
    "tr": "Evet, tamam",
}


def test_each_language_has_its_yes() -> None:
    assert set(YES) == set(TONGUES)
    assert all(agrees(text) for text in YES.values())


@pytest.mark.parametrize(
    "text",
    [
        "oui",
        "OK",
        "D'accord",
        "c'est bon",
        "Pas de problème",
        "envoie-le",
        "نعم",
        "واه",
        "أوكي",
        "wah",
    ],
)
def test_a_plain_yes(text: str) -> None:
    assert agrees(text)


@pytest.mark.parametrize(
    "text",
    [
        "non",
        "oui mais change l'objet d'abord",
        "attends",
        "pas maintenant",
        "ok, plutôt à Paul",
        "لا",
        "ماشي دوك",
        "c'est quel montant ?",
        "montre-moi la facture",
        "",
    ],
)
def test_anything_else_is_no_yes(text: str) -> None:
    assert not agrees(text)


ASKED = "J'envoie le devis D-2026-0012 de Dupont SA (936,00 € HT) à claire@dupont.fr ?"


@pytest.mark.parametrize(
    "text",
    [
        "oui",
        "Oui, envoie le devis à Claire.",
        "oui c'est bon, tu peux l'envoyer, merci",
        "Oui, à claire@dupont.fr",
        "envoie-lui le devis de Dupont s'il te plaît",
        "euh oui, vas-y",
        "Yes please, send it now",
        "Sí",
        "نعم ابعث الدوفي من فضلك",
        "واه خلاص ابعثه",
    ],
)
def test_a_yes_may_repeat_what_was_asked(text: str) -> None:
    assert agrees(text, ASKED)


@pytest.mark.parametrize(
    "text",
    [
        "envoie-le à paul@dupont.fr",
        "oui, à Paul",
        "ok, demain matin",
        "et si on l'envoyait lundi",
        "si tu veux on en parle",
        "envoie la facture aussi",
        "نعم ابعث الفاكتور",
        "oui et crée la facture d'acompte",
        "oui ?",
        "نعم ابعثه غدوة",
        "ابعثه لبول",
    ],
)
def test_a_yes_that_adds_something_is_asked_again(text: str) -> None:
    """Another address, another day, another order: nothing leaves on it."""
    assert not agrees(text, ASKED)
