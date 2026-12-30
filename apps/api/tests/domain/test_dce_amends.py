import pytest

from app.domain.dce import AMENDS_MAX, amends


@pytest.mark.parametrize(
    "path",
    [
        "DCE/Additif n°1.pdf",
        "Avis_rectificatif.pdf",
        "26-1187 - Report de la DLRO.pdf",
        "erratum.docx",
        "QR-4-9.pdf",
        "Q&R n°2.pdf",
        "Questions-Réponses 10-21.docx",
        "Réponses aux questions.pdf",
    ],
)
def test_its_name_says_so(path: str) -> None:
    assert amends(path, "Madame, Monsieur,")


@pytest.mark.parametrize(
    "text",
    [
        "La date limite de remise des offres est reportée au 15 janvier 2027 à 12 h 00.",
        "Objet : report de la date de remise des plis",
        "La date limite de réception des offres, fixée au 24 décembre, est repoussée",
    ],
)
def test_its_text_says_so(text: str) -> None:
    assert amends("DCE/courrier 12.pdf", text)


def test_the_other_pieces_keep_their_place() -> None:
    assert not amends("DCE/RC.pdf", "Date limite de remise des offres : 24 décembre 2026 à 12 h")
    assert not amends("DCE/Cadre de réponse technique.docx", "Vos réponses")
    assert not amends("DCE/CCTP modificatif.pdf", "x" * (AMENDS_MAX + 1))
