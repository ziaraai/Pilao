from app.domain.page_search import PASSAGE, search, stems

PAGES = [
    ("RC.pdf", 1, "RÈGLEMENT DE LA CONSULTATION\nDate limite : 24 décembre 2026"),
    ("RC.pdf", 4, "Critères\nPrix 40 %\nValeur technique 60 %"),
    ("Report.pdf", 1, "La date limite de remise des offres est reportée au 15 janvier 2027."),
    ("CCTP.pdf", 9, "Vitrerie intérieure\n" + "Texte sans rapport. " * 80 + "\nPénalités : 500 €"),
]


def test_accents_plurals_and_small_words_do_not_matter() -> None:
    assert stems("Quelles sont les pénalités du CCTP ?") == ["penalite"]
    (found,) = search(PAGES, "les pénalites", 5)
    assert (found.file, found.page) == ("CCTP.pdf", 9)
    assert "500 €" in found.text and len(found.text) <= PASSAGE + 200


def test_the_passage_with_the_most_words_comes_first() -> None:
    found = search(PAGES, "date limite reportée", 5)
    assert [(f.file, f.page) for f in found] == [("Report.pdf", 1), ("RC.pdf", 1)]
    assert search(PAGES, "date limite reportée", 1) == found[:1]


def test_nothing_is_nothing() -> None:
    assert search(PAGES, "piscine olympique", 5) == [] and search([], "date", 5) == []


def test_a_very_long_line_is_cut() -> None:
    (found,) = search([("a", 1, "mot " * 2000 + "amiante")], "amiante", 5)
    assert "amiante" in found.text and len(found.text) <= PASSAGE
