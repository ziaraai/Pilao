"""What a new analysis changes of the one before (ADR-077): the facts, never a rewording."""

import copy
from typing import Any

from app.domain.analysis_diff import Change, compare, told
from tests.domain.test_analysis_points import SRC, sheet

NEW = {"file": "Report.pdf", "page": 1, "dce_file_id": "g"}


def changes(after: dict[str, Any]) -> list[tuple[str, str, str | None, str | None]]:
    return [(c.kind, c.label, c.before, c.after) for c in compare(sheet(), after)]


def test_the_same_sheet_said_otherwise_changes_nothing() -> None:
    after = copy.deepcopy(sheet())
    assert changes(after) == []
    after["requirements"] = [
        {"ref": "CCTP-1", "text": "Vitrerie", "source": SRC},  # numbered otherwise
        {"ref": "CCTP-2", "text": "Les bureaux sont faits avant 8h", "source": SRC},
        {"ref": "CCTP-3", "text": "Couverture en zinc", "source": SRC},
    ]
    after["watch_points"][0]["text"] = "La visite est obligatoire, sinon rejet"
    after["key_info"]["buyer_name"] = {"value": "VILLE DE LYON", "source": NEW}
    after["required_documents"][0]["name"] = "Certificat Qualibat 2111"
    assert changes(after) == []


def test_a_date_an_amount_and_the_visit_are_told_with_before_and_after() -> None:
    after = sheet()
    after["key_info"]["submission_deadline"] = {
        "value": "2027-01-15T12:00:00+01:00",
        "source": NEW,
    }
    after["key_info"]["estimated_amount_eur_ht"] = {"value": 150000.0, "source": NEW}
    after["site_visit"] = {"mandatory": False, "dates": [], "details": None, "source": NEW}
    found = compare(sheet(), after)
    assert [(c.kind, c.label, c.before, c.after) for c in found] == [
        ("new", "Date limite", None, "vendredi 15 janvier 2027 à 12:00"),
        ("changed", "Montant", "120 000,00 € HT", "150 000,00 € HT"),
        ("changed", "Visite", "obligatoire, dimanche 20 décembre 2026", "pas obligatoire"),
    ]
    assert found[0].source == NEW


def test_what_came_and_what_left_a_list() -> None:
    after = sheet()
    after["watch_points"] = [
        {"text": "Pénalités de 250 € par jour", "title": None, "source": NEW},
        {"text": "Reprise du personnel en place", "title": "Annexe 7", "source": NEW},
    ]
    after["required_documents"].append({"name": "DUME", "phase": "candidature", "source": NEW})
    assert changes(after) == [
        ("new", "Pièce à fournir", None, "DUME"),
        (
            "changed",
            "Point de vigilance",
            "Pénalités de 100 € par jour",
            "Pénalités de 250 € par jour",
        ),
        ("new", "Point de vigilance", None, "Annexe 7 : Reprise du personnel en place"),
        (
            "gone",
            "Point de vigilance",
            "Visite : Visite obligatoire sous peine de rejet",
            None,
        ),
    ]


def test_the_criteria_and_the_lots() -> None:
    after = sheet()
    after["award_criteria"] = [
        {"name": "Prix", "weight_pct": 60.0, "subcriteria": [], "source": NEW},
        {"name": "Délai", "weight_pct": 40.0, "subcriteria": [], "source": NEW},
    ]
    after["key_info"]["lots"].append({"number": "2", "title": "Façades", "source": NEW})
    assert changes(after) == [
        ("new", "Lot", None, "Lot 2 : Façades"),
        ("changed", "Critère de notation", "Prix : 40 %", "Prix : 60 %"),
        ("new", "Critère de notation", None, "Délai : 40 %"),
    ]


def test_it_is_told_in_a_few_lines() -> None:
    assert told([]) == "Rien n'a changé par rapport à l'analyse d'avant."
    one = Change("changed", "Date limite", "24 décembre", "15 janvier", NEW)
    text = told([one, Change("new", "Exigence du CCTP", None, "Vitres", SRC)])
    assert text == (
        "Ce qui a changé :\n"
        "- Date limite : 15 janvier, avant c'était 24 décembre (Report.pdf, page 1)\n"
        "- Nouveau, exigence du CCTP : Vitres (RC.pdf, page 6)"
    )
    many = [Change("gone", "Exigence du CCTP", f"n° {n}", None, None) for n in range(12)]
    lines = told(many).splitlines()
    assert lines[1] == "- N'y est plus, exigence du CCTP : n° 0" and len(lines) == 10
    assert lines[-1] == "Et 4 autres changements dans l'analyse."
