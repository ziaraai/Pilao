"""The lengths and the dates of the works, as the analysis cites them: given to every chapter of
the memoir, and written instead of asked « d'après le planning »."""

from typing import Any

from app.domain.market_calendar import calendar, with_calendar

PLANNING = {"file": "DCE/Planning.pdf", "page": 2}
DATA: dict[str, Any] = {
    "key_info": {"duration": {"value": "Du 02/02/2027 au 30/06/2027", "source": PLANNING}},
    "requirements": [
        {"ref": "CCTP-1", "text": "Phase A : nettoyage en 15 jours", "source": PLANNING},
        {"ref": "CCTP-2", "text": "Phase B : 5 jours avant la livraison", "source": PLANNING},
        {"ref": "CCTP-3", "text": "Passage quotidien avant 8h", "category": "schedule"},
        {"ref": "CCTP-4", "text": "Vitrerie lavée une fois par trimestre"},
    ],
    "watch_points": [
        {"title": "Délai court", "text": "Préparation du chantier : 3 semaines", "source": None},
        {"title": "Pénalités", "text": "300 € par jour après 5 jours de retard"},
        {"title": "Validité", "text": "Offre valable 120 jours"},
        {"title": "Paiement", "text": "Délai de paiement de 30 jours"},
    ],
}


def test_the_lengths_of_the_works_are_found_wherever_the_analysis_cites_them() -> None:
    assert [(d.text, d.ref) for d in calendar(DATA)] == [
        ("Durée : Du 02/02/2027 au 30/06/2027", None),
        ("Phase A : nettoyage en 15 jours", "CCTP-1"),
        ("Phase B : 5 jours avant la livraison", "CCTP-2"),
        ("Délai court : Préparation du chantier : 3 semaines", None),
    ]
    assert calendar({}) == [] and calendar({"requirements": None, "watch_points": [{}]}) == []


def test_a_phase_is_kept_even_told_with_its_penalty() -> None:
    def kept(text: str, file: str = "DCE/CCAP.pdf") -> bool:
        row = {"title": None, "text": text, "source": {"file": file, "page": 3}}
        return bool(calendar({"watch_points": [row]}))

    assert kept("15 jours pour la phase A, 5 jours pour la phase B, pénalités de 2/1 000")
    assert kept("OPR 15 j avant la réception") and kept("Livraison de la zone 2 en semaine 12")
    assert kept("Questions posées sous 6 jours", "DCE/Planning prévisionnel.pdf")
    assert not kept("Pénalité de 300 € par jour, 5 jours après la mise en demeure")
    assert not kept("Les travaux sont payés à 30 jours, facturation mensuelle")


def test_what_the_planning_says_is_written_not_asked() -> None:
    asked = (
        "Les OPR se tiennent [À COMPLÉTER : numéro, zones et dates prévisionnelles des OPR et de "
        "la livraison de chaque phase, d'après le planning]."
    )
    text = with_calendar(asked, calendar(DATA))
    assert "À COMPLÉTER" not in text
    assert text == (
        "Les OPR se tiennent selon le planning du marché (Planning.pdf, page 2) : Phase A : "
        "nettoyage en 15 jours ; Phase B : 5 jours avant la livraison."
    )
    twice = with_calendar(f"{asked}\n\n{asked}", calendar(DATA))
    assert twice.count("15 jours") == 1 and "aux dates du planning du marché" in twice


def test_each_line_keeps_its_own_page() -> None:
    ccap = {"file": "DCE/CCAP.pdf", "page": 7}
    rows = [
        {"text": "Phase A : nettoyage en 15 jours", "source": PLANNING},
        {"text": "Phase B : travaux en 5 jours | nuit", "source": ccap},
    ]
    asked = "| Dates | [À COMPLÉTER : durée de chaque phase, d’après le calendrier] |"
    assert with_calendar(asked, calendar({"requirements": rows})) == (
        "| Dates | selon le planning du marché : Phase A : nettoyage en 15 jours (Planning.pdf, "
        "page 2) ; Phase B : travaux en 5 jours / nuit (CCAP.pdf, page 7) |"
    )


def test_what_only_the_company_knows_is_still_asked() -> None:
    for marker in (
        "[À COMPLÉTER : nom du responsable du planning]",
        "[À COMPLÉTER : planning de formation des agents]",
        "[À COMPLÉTER : nombre d'agents, d'après le planning]",
    ):
        assert with_calendar(marker, calendar(DATA)) == marker
    asked = "[À COMPLÉTER : dates de livraison, selon le planning]"
    assert with_calendar(asked, []) == asked  # nothing read: nothing invented
