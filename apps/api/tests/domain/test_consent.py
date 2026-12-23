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
        "oui envoie la facture",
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
