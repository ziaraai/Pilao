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


# ---------- a clause that departs from the general rule ------------------------------------

GENERAL = (
    "Article 11 - Délais et pénalités\n"
    "11.1 - Rappel de la règle générale\n"
    "Le CCAG prévoit, en cas de retard dans l'exécution des travaux, une pénalité journalière de "
    "1/3 000 du montant du marché, pénalités de retard comprises dans le décompte.\n"
)
FILLER = "Le titulaire remet chaque semaine un compte rendu de chantier au maître d'œuvre.\n" * 9
OWN = (
    "11.3 - Pénalités de retard\n"
    "Par dérogation à l'article 19.2 du CCAG, tout retard entraîne une pénalité de 2/1 000 du\n"
    "montant du lot par jour calendaire, avec un minimum de 300 € HT par jour.\n"
)


def test_the_clause_that_departs_from_the_general_rule_is_given_and_first() -> None:
    page = ("CCAP.pdf", 15, GENERAL + FILLER + OWN)
    (found,) = search([page], "pénalités retard", 5)
    assert "2/1 000" in found.text and "300 € HT par jour." in found.text
    assert found.text.index("2/1 000") < found.text.index("1/3 000")
    assert found.departs


def test_a_page_that_departs_comes_before_one_that_recalls_the_rule() -> None:
    pages = [("CCAG.pdf", 3, GENERAL), ("CCAP.pdf", 15, OWN)]
    assert [f.file for f in search(pages, "pénalités retard", 5)] == ["CCAP.pdf", "CCAG.pdf"]


def test_a_sentence_is_never_cut_before_its_end() -> None:
    long = "Le titulaire nettoie les locaux. " * 19
    text = f"{long}\nTout retard entraîne une pénalité\nde 2/1 000 du montant du lot,\n" + (
        "calculée par jour calendaire,\nsans mise en demeure, avec un minimum\nde 300 € par jour.\n"
        "Autre article."
    )
    (found,) = search([("CCAP.pdf", 4, text)], "pénalité retard", 5)
    assert "de 2/1 000" in found.text and "300 € par jour." in found.text
