"""The two public lists « Qui a gagné avant » reads (ADR-096): the shapes are those of real
replies (27/12), the companies that won are fictitious."""

import json
from datetime import date
from typing import Any

import httpx
import pytest

from app.domain.past_awards import Winner
from app.integrations.boamp import BoampClient
from app.integrations.boamp_awards import read_awards, read_buyer
from app.integrations.decp import DecpClient, DecpUnavailable, to_award
from app.integrations.recherche_entreprises import RechercheEntreprisesClient

SIGNED: dict[str, Any] = {
    "id": "2022SF37",
    "nature": "Marché",
    "objet": "NETTOYAGE DES LOCAUX",
    "codecpv": "90911200-8",
    "procedure": "Appel d'offres ouvert",
    "titulaire_id_1": "55210055400013",
    "titulaire_typeidentifiant_1": "SIRET",
    "titulaire_id_2": "CDL",
    "acheteur_id": "28600001300032",
    "dureemois": 48,
    "datenotification": "2022-12-30",
    "montant": 323477.0,
    "offresrecues": "7",
    "source": "AWS",
}


def test_a_signed_contract() -> None:
    a = to_award(SIGNED, "decp-2022-marches-valides")
    assert a is not None
    assert (a.source, a.reference, a.title) == ("decp", "2022SF37", "NETTOYAGE DES LOCAUX")
    assert (a.signed_on, a.months, a.amount_cents) == (date(2022, 12, 30), 48, 32_347_700)
    assert (a.offers, a.ceiling, a.cpv) == (7, False, "90911200")
    assert a.winners == (Winner(None, "55210055400013"),)
    assert a.url == (
        "https://data.economie.gouv.fr/explore/dataset/decp-2022-marches-valides/table/"
        "?q=acheteur_id%3A%2228600001300032%22%20AND%20id%3A%222022SF37%22"
    )


def test_a_framework_agreement_only_says_a_ceiling() -> None:
    a = to_award({**SIGNED, "nature": "Accord-cadre"}, "d")
    b = to_award({**SIGNED, "techniques": "Accord-cadre, Sans objet"}, "d")
    assert a is not None and b is not None and a.ceiling and b.ceiling


def test_what_the_list_does_not_say_is_not_said() -> None:
    a = to_award(
        {
            **SIGNED,
            "offresrecues": "MQ NC",
            "montant": 186.78,  # a unit price, not the amount of a contract
            "dureemois": 0,
            "titulaire_id_1": 6780042503681,  # a number that lost its first zeros
        },
        "d",
    )
    assert a is not None
    assert (a.offers, a.amount_cents, a.months) == (None, None, None)
    assert a.winners == (Winner(None, "06780042503681"),)
    assert to_award({**SIGNED, "objet": None}, "d") is None
    assert to_award({**SIGNED, "datenotification": "bientôt"}, "d") is None


def test_an_amendment_changes_the_amount_and_the_length() -> None:
    a = to_award({**SIGNED, "montantmodification": "350000.0", "dureemoismodification": 54}, "d")
    assert a is not None and (a.amount_cents, a.months) == (35_000_000, 54)
    odd = to_award({**SIGNED, "montantmodification": "CDL", "dureemoismodification": "NC"}, "d")
    assert odd is not None and (odd.amount_cents, odd.months) == (32_347_700, 48)


def test_both_lists_of_signed_contracts_are_asked() -> None:
    asked: list[tuple[str, dict[str, str]]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        asked.append((request.url.path, dict(request.url.params)))
        rows = [SIGNED] if "2022" in request.url.path else [{**SIGNED, "id": "older"}]
        return httpx.Response(200, json={"total_count": 1, "results": rows})

    client = DecpClient("https://d.test/v2.1", httpx.Client(transport=httpx.MockTransport(handler)))
    found = client.contracts("286000013", ("909", "906"), ("nettoyage", "proprete"))
    assert [a.reference for a in found] == ["2022SF37", "older"]
    assert sorted(path for path, _ in asked) == [
        "/v2.1/catalog/datasets/decp-2022-marches-valides/records",
        "/v2.1/catalog/datasets/decp-v3-marches-valides/records",
    ]
    where = asked[0][1]["where"]
    assert where == (
        'startswith(acheteur_id,"286000013") and (startswith(codecpv,"909") or '
        'startswith(codecpv,"906") or search(objet,"nettoyage") or search(objet,"proprete"))'
    )
    assert asked[0][1]["order_by"] == "datenotification desc"


def test_a_number_that_is_not_one_is_never_sent() -> None:
    client = DecpClient("https://d.test", httpx.Client(transport=httpx.MockTransport(_never)))
    with pytest.raises(ValueError):
        client.contracts('1") or ("', ("909",), ())


def _never(request: httpx.Request) -> httpx.Response:
    raise AssertionError(request.url)


def test_the_list_that_does_not_answer_is_said() -> None:
    def down(request: httpx.Request) -> httpx.Response:
        return httpx.Response(503)

    client = DecpClient(
        "https://d.test", httpx.Client(transport=httpx.MockTransport(down)), sleep=lambda _: None
    )
    with pytest.raises(DecpUnavailable):
        client.contracts("286000013", ("909",), ())


# ---------- award notices of the BOAMP -----------------------------------------------------


def record(donnees: dict[str, Any], **k: Any) -> dict[str, Any]:
    return {
        "idweb": "26-21195",
        "objet": "Nettoyage des locaux du syndicat",
        "nomacheteur": "Syndicat du Lac",
        "dateparution": "2026-02-10",
        "url_avis": "https://www.boamp.fr/pages/avis/?q=idweb:26-21195",
        "donnees": json.dumps(donnees),
        **k,
    }


def org(ref: str, name: str, number: str, postal: str = "64100") -> dict[str, Any]:
    return {
        "efac:Company": {
            "cac:PartyIdentification": {"cbc:ID": ref},
            "cac:PartyName": {"cbc:Name": {"@languageID": "FRA", "#text": name}},
            "cac:PostalAddress": {"cbc:PostalZone": postal, "cbc:CityName": "Bayonne"},
            "cac:PartyLegalEntity": {"cbc:CompanyID": number},
        }
    }


def eforms() -> dict[str, Any]:
    """Two lots: the first one won by a group of two, the second one without winner."""
    return {
        "EFORMS": {
            "ContractAwardNotice": {
                "cac:ContractingParty": {
                    "cac:Party": {"cac:PartyIdentification": {"cbc:ID": "ORG-0001"}}
                },
                "cac:ProcurementProjectLot": [
                    {
                        "cbc:ID": "LOT-0001",
                        "cac:ProcurementProject": {
                            "cbc:Name": {"#text": "Lot 1 : nettoyage des locaux"},
                            "cac:PlannedPeriod": {
                                "cbc:DurationMeasure": {"@unitCode": "YEAR", "#text": "4"}
                            },
                        },
                    },
                    {
                        "cbc:ID": "LOT-0002",
                        "cac:ProcurementProject": {"cbc:Name": {"#text": "Lot 2 : vitrerie"}},
                    },
                ],
                "ext:UBLExtensions": {
                    "ext:UBLExtension": {
                        "ext:ExtensionContent": {
                            "efext:EformsExtension": {
                                "efac:NoticeResult": {
                                    "efac:LotResult": [
                                        {
                                            "cbc:TenderResultCode": {"#text": "selec-w"},
                                            "efac:LotTender": [
                                                {"cbc:ID": "TEN-0001"},
                                                {"cbc:ID": "TEN-0002"},
                                            ],
                                            "efac:ReceivedSubmissionsStatistics": [
                                                {
                                                    "efbc:StatisticsCode": {"#text": "t-esubm"},
                                                    "efbc:StatisticsNumeric": "3",
                                                },
                                                {
                                                    "efbc:StatisticsCode": {"#text": "tenders"},
                                                    "efbc:StatisticsNumeric": "4",
                                                },
                                            ],
                                            "efac:SettledContract": {"cbc:ID": "CON-0001"},
                                            "efac:TenderLot": {"cbc:ID": "LOT-0001"},
                                        },
                                        {
                                            "cbc:TenderResultCode": {"#text": "clos-nw"},
                                            "efac:TenderLot": {"cbc:ID": "LOT-0002"},
                                        },
                                    ],
                                    "efac:LotTender": [
                                        {
                                            "cbc:ID": "TEN-0001",
                                            "cac:LegalMonetaryTotal": {
                                                "cbc:PayableAmount": {
                                                    "@currencyID": "EUR",
                                                    "#text": "290648.04",
                                                }
                                            },
                                            "efac:TenderingParty": {"cbc:ID": "TPA-0001"},
                                        },
                                        {
                                            "cbc:ID": "TEN-0002",  # an offer that lost
                                            "efac:TenderingParty": {"cbc:ID": "TPA-0002"},
                                        },
                                    ],
                                    "efac:SettledContract": {
                                        "cbc:ID": "CON-0001",
                                        "cbc:AwardDate": "2000-01-01Z",
                                        "cbc:IssueDate": "2026-01-28Z",
                                        "efac:LotTender": {"cbc:ID": "TEN-0001"},
                                    },
                                    "efac:TenderingParty": [
                                        {
                                            "cbc:ID": "TPA-0001",
                                            "efac:Tenderer": [
                                                {"cbc:ID": "ORG-0003"},
                                                {"cbc:ID": "ORG-0004"},
                                            ],
                                        },
                                        {
                                            "cbc:ID": "TPA-0002",
                                            "efac:Tenderer": {"cbc:ID": "ORG-0005"},
                                        },
                                    ],
                                },
                                "efac:Organizations": {
                                    "efac:Organization": [
                                        org(
                                            "ORG-0001", "Syndicat du Lac", "25740000100018", "74960"
                                        ),
                                        org("ORG-0003", "PROPRE NET", "55210055400013"),
                                        org("ORG-0004", "VITRES ET CIE", "44402"),
                                        org("ORG-0005", "PERDANT", "44306184100047"),
                                    ]
                                },
                            }
                        }
                    }
                },
            }
        }
    }


def test_a_european_award() -> None:
    [one] = read_awards(record(eforms()))
    assert (one.source, one.reference, one.lot) == ("boamp", "26-21195", "1")
    assert one.title == "Lot 1 : nettoyage des locaux"
    assert not one.by_notice and one.signed_on == date(
        2026, 1, 28
    )  # 1 January 2000 is a date nobody typed
    assert (one.months, one.amount_cents, one.offers, one.ceiling) == (48, 29_064_804, 4, False)
    # the group that won, not the offer that lost; a number that is no SIRET is not kept
    assert one.winners == (
        Winner("PROPRE NET", "55210055400013"),
        Winner("VITRES ET CIE", None),
    )
    assert one.url == "https://www.boamp.fr/pages/avis/?q=idweb:26-21195"


def test_a_european_framework_agreement_says_its_ceiling() -> None:
    notice = eforms()
    result = notice["EFORMS"]["ContractAwardNotice"]["ext:UBLExtensions"]["ext:UBLExtension"][
        "ext:ExtensionContent"
    ]["efext:EformsExtension"]["efac:NoticeResult"]
    result["efac:LotTender"][0]["cac:LegalMonetaryTotal"]["cbc:PayableAmount"]["#text"] = "1"
    result["efac:LotResult"][0]["efac:FrameworkAgreementValues"] = {
        "cbc:MaximumValueAmount": {"@currencyID": "EUR", "#text": "200000"}
    }
    [one] = read_awards(record(notice))
    assert (one.amount_cents, one.ceiling) == (20_000_000, True)


def test_an_award_of_before_2024() -> None:
    decision = {
        "ATTRIBUE": "",
        "NUM_LOT": "2",
        "INTITULE": "Nettoyage des centres de santé",
        "TITULAIRE": {"DENOMINATION": "PROPRE NET", "CP": "69800"},
        "RENSEIGNEMENT": {
            "DATE_ATTRIBUTION": "2023-04-05",
            "NB_OFFRE_RECU": "5",
            "MONTANT": {"@DEVISE": "EUR", "#text": "46680.12"},
        },
    }
    notice = {
        "IDENTITE": {"DENOMINATION": "Caisse", "CODE_IDENT_NATIONAL": "51431693400074"},
        "OBJET": {"TITRE_MARCHE": "Nettoyage des locaux"},
        "ATTRIBUTION": {"DECISION": [decision, {"NON_ATTRIBUE": "", "NUM_LOT": "3"}]},
    }
    [one] = read_awards(record(notice, dateparution="2023-05-11"))
    assert (one.lot, one.title) == ("2", "Nettoyage des centres de santé")
    assert (one.signed_on, one.offers, one.amount_cents) == (date(2023, 4, 5), 5, 4_668_012)
    assert one.winners == (Winner("PROPRE NET", None),)


def test_a_small_award_written_in_words() -> None:
    text = (
        "Nombre d'offres reçues : 1\nDate d'attribution : 08/12/26\nMarché n° : 2026-1450\n"
        "Association Les Ateliers, 2 Av Du Mal Joffre, 68100 Mulhouse\n"
        "Montant Ht  : 184 464,00 Euros"
    )
    notice = {
        "FNSimple": {
            "organisme": {"nomOfficiel": "CNFPT", "codeIdentificationNational": "18001404500017"},
            "attribution": {
                "natureMarche": {"intitule": "NETTOYAGE DES LOCAUX DU SITE DE COLMAR"},
                "attributionMarche": text,
            },
        }
    }
    [one] = read_awards(record(notice))
    assert (one.signed_on, one.offers, one.amount_cents) == (date(2026, 12, 8), 1, 18_446_400)
    assert one.winners == (Winner("Association Les Ateliers", None),)
    assert one.note is None


def test_a_small_award_nobody_can_read_by_rule_is_shown_as_written() -> None:
    notice = {
        "FNSimple": {
            "attribution": {
                "natureMarche": {"intitule": "Nettoyage de locaux"},
                "attributionMarche": "Lot 1 titulaire PROPRE NET montant annuel 17 419.53 Euros HT",
            }
        }
    }
    [one] = read_awards(record(notice))
    assert one.winners == () and one.amount_cents is None
    assert one.note == "Lot 1 titulaire PROPRE NET montant annuel 17 419.53 Euros HT"
    assert one.signed_on == date(2026, 2, 10) and one.by_notice  # the day it was published


@pytest.mark.parametrize("donnees", ["", "{", "[]", {"EFORMS": {}}, {"EFORMS": {"X": None}}, None])
def test_an_odd_award_gives_nothing(donnees: Any) -> None:
    assert read_awards({"idweb": "26-1", "objet": "Nettoyage", "donnees": donnees}) == []


def test_the_buyer_of_a_notice() -> None:
    buyer = read_buyer(record(eforms()))
    assert (buyer.siret, buyer.name, buyer.department) == (
        "25740000100018",
        "Syndicat du Lac",
        "74",
    )
    small = {
        "FNSimple": {
            "organisme": {
                "nomOfficiel": "Ville d&#039;Ici",
                "codeIdentificationNational": "71822",  # the platform's own number
                "cp": "97200",
            }
        }
    }
    buyer = read_buyer(record(small, nomacheteur="Ville d&#039;Ici"))
    assert (buyer.siret, buyer.name, buyer.department) == (None, "Ville d'Ici", "972")
    tiny = {"MAPA": {"organisme": {"acheteurPublic": "Commune", "adr": {"cp": "77610"}}}}
    assert read_buyer(record(tiny)).department == "77"
    assert read_buyer({"idweb": "1"}).name is None


def test_the_awards_of_a_buyer_are_asked_with_its_name_and_its_number() -> None:
    asked: list[dict[str, str]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        asked.append(dict(request.url.params))
        return httpx.Response(200, json={"results": [record(eforms())]})

    client = BoampClient("https://b.test", httpx.Client(transport=httpx.MockTransport(handler)))
    rows = client.awards('Ville d\'Ici "x"', "25740000100018", ("nettoyage",), date(2018, 1, 1))
    assert len(rows) == 1
    assert asked[0]["where"] == (
        "nature = \"ATTRIBUTION\" and dateparution >= date'2018-01-01' and "
        '(search(nomacheteur,"Ville d\'Ici x") or search(donnees,"25740000100018")) and '
        '(search(objet,"nettoyage"))'
    )
    assert client.notices_of("Ville d'Ici")
    assert asked[1]["where"] == 'search(nomacheteur,"Ville d\'Ici")'


# ---------- the registry --------------------------------------------------------------------


def registry(results: list[dict[str, Any]], asked: list[dict[str, str]]) -> Any:
    def handler(request: httpx.Request) -> httpx.Response:
        asked.append(dict(request.url.params))
        return httpx.Response(200, json={"results": results})

    http = httpx.Client(transport=httpx.MockTransport(handler))
    return RechercheEntreprisesClient("https://api.test", http)


TOWN = {
    "siren": "219300662",
    "nom_raison_sociale": "COMMUNE DE ST DENIS",
    "nom_complet": "COMMUNE DE ST DENIS (MAIRIE)",
    "nature_juridique": "7210",
    "siege": {"departement": "93"},
}


def test_a_public_body_is_found_by_its_name() -> None:
    asked: list[dict[str, str]] = []
    far = {**TOWN, "siren": "219740115", "siege": {"departement": "974"}}
    club = {**TOWN, "siren": "439190216", "nature_juridique": "9220"}
    client = registry([far, TOWN, club], asked)
    assert client.public_body("Ville de Saint-Denis", "93") == "219300662"
    assert asked == [
        {"q": "commune de saint denis", "page": "1", "per_page": "25", "departement": "93"}
    ]


def test_two_bodies_of_the_same_name_are_nobody() -> None:
    far = {**TOWN, "siren": "219740115", "siege": {"departement": "974"}}
    assert registry([far, TOWN], []).public_body("Ville de Saint-Denis", None) is None


def test_the_name_of_a_company_by_its_number() -> None:
    asked: list[dict[str, str]] = []
    result = {"siren": "552100554", "nom_raison_sociale": "PROPRE NET", "nom_complet": "X"}
    client = registry([result], asked)
    assert client.name_of("55210055400013") == "PROPRE NET"
    assert client.name_of("55210055400021") == "PROPRE NET"  # the same company: not asked again
    assert asked == [{"q": "552100554", "page": "1", "per_page": "1"}]
    assert registry([{**result, "siren": "1"}], []).name_of("55210055400013") is None
    for hidden in ("[NON-DIFFUSIBLE]", "[ND]"):  # a person who asked not to be published
        kept = {"siren": "552100554", "nom_raison_sociale": None, "nom_complet": hidden}
        assert registry([kept], []).name_of("55210055400013") is None
