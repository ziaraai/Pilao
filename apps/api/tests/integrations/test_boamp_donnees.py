"""« donnees » of a BOAMP notice (P3-01). The eForms record below follows the UBL tree seen
on the server (``EFORMS`` → ``ContractNotice`` → ``ext:UBLExtensions``, ``@languageID`` /
``#text`` values) with the eForms paths of the procedure, the lots and the documents; the
national record is hand-written: its real shape is checked with ``--essai``."""

import json

from app.integrations.boamp_donnees import parse

EFORMS = {
    "EFORMS": {
        "ContractNotice": {
            "ext:UBLExtensions": {"ext:UBLExtension": {}},
            "cac:ContractingParty": {
                "cbc:BuyerProfileURI": "https://www.marches-publics.info/acheteur/42"
            },
            "cac:ProcurementProject": {
                "cbc:ID": {"@schemeName": "InternalID", "#text": "DAF_2026_000598"},
                "cbc:Name": {"@languageID": "FRA", "#text": "Nettoyage des locaux"},
                "cbc:Description": [
                    {"@languageID": "ENG", "#text": "Cleaning of the offices"},
                    {"@languageID": "FRA", "#text": "Nettoyage quotidien des bureaux et vitrerie"},
                ],
                "cac:RequestedTenderTotal": {
                    "cbc:EstimatedOverallContractAmount": {"@currencyID": "EUR", "#text": "1200000"}
                },
            },
            "cac:ProcurementProjectLot": [
                {
                    "cbc:ID": {"@schemeName": "Lot", "#text": "LOT-0001"},
                    "cac:TenderingTerms": {
                        "cac:CallForTendersDocumentReference": {
                            "cac:Attachment": {
                                "cac:ExternalReference": {
                                    "cbc:URI": "https://www.marches-publics.info/dce/1877603"
                                }
                            }
                        }
                    },
                    "cac:ProcurementProject": {
                        "cbc:Name": {"@languageID": "FRA", "#text": "Siège social"},
                        "cac:RequestedTenderTotal": {
                            "cbc:EstimatedOverallContractAmount": {"#text": "800000"}
                        },
                    },
                },
                {
                    "cbc:ID": {"@schemeName": "Lot", "#text": "LOT-0002"},
                    "cac:ProcurementProject": {
                        "cbc:Name": {"@languageID": "FRA", "#text": "Agences"},
                        "cac:RequestedTenderTotal": {
                            "cbc:EstimatedOverallContractAmount": {"#text": "400000"}
                        },
                    },
                },
            ],
        }
    }
}


def test_an_eforms_notice() -> None:
    d = parse(json.dumps(EFORMS))
    assert d.description == "Nettoyage quotidien des bureaux et vitrerie"  # French first
    assert d.amount_eur == 1_200_000
    assert d.documents_url == "https://www.marches-publics.info/dce/1877603"
    assert [(lot.number, lot.title, lot.amount_eur) for lot in d.lots] == [
        ("LOT-0001", "Siège social", 800_000),
        ("LOT-0002", "Agences", 400_000),
    ]


def test_eforms_fallbacks() -> None:
    notice = json.loads(json.dumps(EFORMS))
    root = notice["EFORMS"]["ContractNotice"]
    del root["cac:ProcurementProject"]["cac:RequestedTenderTotal"]  # sum of the lots
    del root["cac:ProcurementProjectLot"][0]["cac:TenderingTerms"]  # the buyer profile
    d = parse(json.dumps(notice))
    assert d.amount_eur == 1_200_000
    assert d.documents_url == "https://www.marches-publics.info/acheteur/42"
    root["cac:ProcurementProjectLot"] = root["cac:ProcurementProjectLot"][0]  # one lot: none
    assert parse(json.dumps(notice)).lots == []


def test_a_national_notice_by_field_names() -> None:
    d = parse(
        json.dumps(
            {
                "FNSimple": {
                    "initial": {
                        "communication": {
                            "urlProfilAcheteur": "https://www.achatpublic.com/acheteur",
                            "urlDocConsul": "https://www.achatpublic.com/dce/123",
                        },
                        "description": {
                            "objet": "Entretien des locaux de la mairie",
                            "descriptionDetaillee": "Nettoyage quotidien de la mairie et des écoles",
                            "valeurEstimee": {"valeur": "45 000,00", "devise": "EUR"},
                            "dureeMois": "36",
                        },
                    }
                }
            }
        )
    )
    assert d.description == "Nettoyage quotidien de la mairie et des écoles"  # the longest
    assert d.amount_eur == 45_000
    assert d.documents_url == "https://www.achatpublic.com/dce/123"


def test_odd_donnees_give_nothing() -> None:
    for raw in (None, "", "pas du json", "[1, 2]", json.dumps({"EFORMS": {"X": "y"}})):
        d = parse(raw)
        assert (d.description, d.amount_eur, d.documents_url, d.lots) == (None, None, None, [])


def test_links_are_decoded() -> None:
    """Seen on the server (26-106841): « …dematEnt.login&amp;type=DCE&amp;IDM=1897167 »."""
    raw = "https://www.marches-publics.info/mpiaws/index.cfm?fuseaction=dematEnt.login&amp;type=DCE&amp;IDM=1897167"
    notice = json.loads(json.dumps(EFORMS))
    lot = notice["EFORMS"]["ContractNotice"]["cac:ProcurementProjectLot"][0]
    lot["cac:TenderingTerms"]["cac:CallForTendersDocumentReference"]["cac:Attachment"][
        "cac:ExternalReference"
    ]["cbc:URI"] = raw
    decoded = raw.replace("&amp;", "&")
    assert parse(json.dumps(notice)).documents_url == decoded
    assert parse(json.dumps({"FNSimple": {"urlDocConsul": raw}})).documents_url == decoded


def test_the_buyers_reference() -> None:
    """What finds the consultation on the buyer's platform (« Tous les DCE », ADR-063)."""
    assert parse(json.dumps(EFORMS)).reference == "DAF_2026_000598"
    simple = {"FNSimple": {"initial": {"communication": {"identifiantInterne": " 26-26 "}}}}
    assert parse(simple).reference == "26-26"
    concession = {"DSP": {"initial": {"descriptionMarche": {"numeroReference": "27CS01"}}}}
    assert parse(concession).reference == "27CS01"
    siret = {"FNSimple": {"organisme": {"codeIdentificationNational": "26870851800017"}}}
    assert parse(siret).reference is None  # the buyer's SIRET is not a reference
    assert parse({"FNSimple": {"identifiantInterne": "x" * 101}}).reference is None
