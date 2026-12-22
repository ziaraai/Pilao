"""The search of the CRM: every word, in any order, without case or accents (ADR-066)."""

import pytest

from app.domain.crm import matches

QUOTE = ["D-2026-0012", "Nettoyage des vitres", "Dupont SA", None]


@pytest.mark.parametrize(
    "q", ["vitres dupont", "DUPONT", "nettoyage vitr", "2026-0012", "  ", None, "—", "d-2026-0012"]
)
def test_found(q: str | None) -> None:
    assert matches(q, QUOTE)


@pytest.mark.parametrize("q", ["vitres martin", "2026-0013", "dupond"])
def test_not_found(q: str) -> None:
    assert not matches(q, QUOTE)


def test_accents_and_apostrophes_do_not_matter() -> None:
    assert matches("ecole l'hermitage", ["École de L’Hermitage"])
    assert matches("ÉCOLE", ["ecole"])
