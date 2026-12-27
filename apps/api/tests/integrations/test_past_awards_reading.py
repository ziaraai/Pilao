"""« Qui a gagné avant », from a notice to the contracts of its buyer (ADR-096)."""

import json
from datetime import date
from typing import Any

import pytest

from app.domain.past_awards import Award, Subject, Winner
from app.integrations.boamp import BoampUnavailable
from app.integrations.decp import DecpUnavailable
from app.integrations.recherche_entreprises import CompanyLookupUnavailable
from app.services.past_awards import Sources, SourcesUnavailable, read

TOWN = "21910201700015"
NET = "55210055400013"


def notice(idweb: str = "26-1", number: str | None = TOWN, **k: Any) -> dict[str, Any]:
    body = {"nomOfficiel": "Ville de Draveil", "codeIdentificationNational": number, "cp": "91210"}
    return {
        "idweb": idweb,
        "objet": "Nettoyage des bâtiments communaux",
        "nomacheteur": "VILLE DE DRAVEIL",
        "dateparution": "2026-12-23",
        "donnees": json.dumps({"FNSimple": {"organisme": body}}),
        **k,
    }


def award_notice(
    winner: str = "PROPRE NET", buyer: str = "Ville de Draveil", number: str | None = TOWN
) -> dict[str, Any]:
    form = {
        "IDENTITE": {"DENOMINATION": buyer, "CODE_IDENT_NATIONAL": number},
        "ATTRIBUTION": {
            "DECISION": {
                "TITULAIRE": {"DENOMINATION": winner},
                "RENSEIGNEMENT": {"DATE_ATTRIBUTION": "2023-02-01", "NB_OFFRE_RECU": "8"},
            }
        },
    }
    return {
        "idweb": "23-9",
        "objet": "Nettoyage des bâtiments communaux",
        "nomacheteur": buyer,
        "dateparution": "2023-03-01",
        "donnees": json.dumps(form),
    }


class Boamp:
    def __init__(self, **k: Any) -> None:
        self.notice: dict[str, Any] | None = k.get("notice", notice())
        self.others: list[dict[str, Any]] = k.get("others", [])
        self.found: list[dict[str, Any]] = k.get("found", [])
        self.down: bool = k.get("down", False)
        self.asked: list[tuple[Any, ...]] = []

    def by_ids(self, ids: list[str]) -> Any:
        if self.down:
            raise BoampUnavailable("down")
        return iter([self.notice] if self.notice else [])

    def notices_of(self, buyer: str) -> list[dict[str, Any]]:
        if self.down:
            raise BoampUnavailable("down")
        return self.others

    def awards(
        self, buyer: str, siret: str | None, words: Any, since: date
    ) -> list[dict[str, Any]]:
        self.asked.append((buyer, siret, words, since))
        if self.down:
            raise BoampUnavailable("down")
        return self.found


class Decp:
    def __init__(self, found: list[Award] | None = None, down: bool = False) -> None:
        self.found, self.down = found or [], down
        self.asked: list[tuple[Any, ...]] = []

    def contracts(self, siren: str, cpv_groups: Any, words: Any) -> list[Award]:
        self.asked.append((siren, tuple(cpv_groups), tuple(words)))
        if self.down:
            raise DecpUnavailable("down")
        return self.found


class Registry:
    def __init__(self, siren: str | None = None, down: bool = False) -> None:
        self.siren, self.down = siren, down
        self.names: list[str] = []
        self.bodies: list[tuple[str, str | None]] = []

    def name_of(self, siret: str) -> str | None:
        self.names.append(siret)
        if self.down:
            raise CompanyLookupUnavailable("down")
        return {NET: "PROPRE NET"}.get(siret)

    def public_body(self, name: str, department: str | None) -> str | None:
        self.bodies.append((name, department))
        if self.down:
            raise CompanyLookupUnavailable("down")
        return self.siren


SUBJECT = Subject(
    "Nettoyage des bâtiments communaux",
    "VILLE DE DRAVEIL",
    cpv_codes=("90911200",),
    published_on=date(2026, 12, 23),
)
SIGNED = Award(
    "decp",
    "2023-1",
    "NETTOYAGE DES BATIMENTS COMMUNAUX",
    date(2023, 2, 20),
    48,
    400_000_00,
    winners=(Winner(None, NET),),
)


def sources(boamp: Any = None, decp: Any = None, registry: Any = None) -> Sources:
    return Sources(decp or Decp(), boamp or Boamp(), registry or Registry())


def test_the_contract_before_with_the_name_of_who_won() -> None:
    decp, boamp = Decp([SIGNED]), Boamp(found=[award_notice()])
    found = read(SUBJECT, "26-1", sources(boamp, decp))
    assert (found.buyer_siren, found.buyer_name, found.missing) == (
        "219102017",
        "VILLE DE DRAVEIL",
        (),
    )
    [one] = found.before
    assert one.winners == (Winner("PROPRE NET", NET),)
    assert (one.months, one.offers) == (48, 8)  # the length from one list, the offers from both
    assert found.others == []
    assert decp.asked == [("219102017", ("909",), ("nettoyage", "proprete", "menage"))]
    assert boamp.asked[0][:2] == ("VILLE DE DRAVEIL", TOWN)


def test_a_buyer_without_number_is_known_by_its_other_notices() -> None:
    boamp = Boamp(
        notice=notice(number="239"),
        others=[
            notice("26-2"),
            notice("26-3", number="1735"),
            notice("26-4", number="25740000100018", nomacheteur="CCAS de Draveil"),
        ],
    )
    decp, registry = Decp([SIGNED]), Registry()
    assert read(SUBJECT, "26-1", sources(boamp, decp, registry)).buyer_siren == "219102017"
    assert registry.bodies == []


def test_else_by_the_registry_with_its_department() -> None:
    registry = Registry("219102017")
    boamp = Boamp(notice=notice(number=None))
    found = read(SUBJECT, "26-1", sources(boamp, Decp([SIGNED]), registry))
    assert found.buyer_siren == "219102017"
    assert registry.bodies == [("VILLE DE DRAVEIL", "91")]


def test_an_unknown_buyer_only_has_what_was_published_under_its_name() -> None:
    decp = Decp([SIGNED])
    boamp = Boamp(
        notice=notice(number=None),
        found=[
            award_notice(number=None),
            award_notice("AUTRE", buyer="Ville de Draveil-sur-Mer", number=None),
        ],
    )
    found = read(SUBJECT, "26-1", sources(boamp, decp))
    assert found.buyer_siren is None and decp.asked == []
    assert [w.name for a in found.before for w in a.winners] == ["PROPRE NET"]


def test_a_namesake_with_another_number_is_left_out() -> None:
    boamp = Boamp(found=[award_notice(number="21740115700011")])
    assert read(SUBJECT, "26-1", sources(boamp)).before == []


def test_one_source_down_is_said_and_the_other_kept() -> None:
    found = read(SUBJECT, "26-1", sources(Boamp(found=[award_notice()]), Decp(down=True)))
    assert found.missing == ("decp",) and len(found.before) == 1
    down = Subject(**{**SUBJECT.__dict__, "buyer_siret": TOWN})
    found = read(down, "26-1", sources(Boamp(down=True), Decp([SIGNED])))
    assert found.missing == ("boamp",) and len(found.before) == 1


def test_nothing_is_concluded_when_no_source_answers() -> None:
    with pytest.raises(SourcesUnavailable):
        read(SUBJECT, "26-1", sources(Boamp(down=True), Decp(down=True)))


def test_a_registry_that_does_not_answer_leaves_the_number() -> None:
    found = read(SUBJECT, "26-1", sources(decp=Decp([SIGNED]), registry=Registry(down=True)))
    assert found.before[0].winners == (Winner(None, NET),)


def test_a_dossier_without_notice_starts_from_the_name() -> None:
    boamp = Boamp(others=[notice("26-2")])
    found = read(SUBJECT, None, sources(boamp, Decp([SIGNED])))
    assert found.buyer_siren == "219102017" and len(found.before) == 1


def test_without_a_buyer_nothing_is_asked() -> None:
    decp, boamp = Decp([SIGNED]), Boamp()
    nobody = Subject("Nettoyage", None)
    found = read(nobody, None, sources(boamp, decp))
    assert found.before == [] and found.others == []
    assert decp.asked == [] and boamp.asked == []
