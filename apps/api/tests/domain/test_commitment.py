"""Which blank of an « acte d'engagement » asks for what (ADR-098). The shapes are those of real
acts (PLACE, Atexo sites); the texts are made up."""

import pytest

from app.domain.commitment import (
    ADVANCE,
    ALONE,
    ALONE_OPTIONS,
    LOT,
    SME,
    Piece,
    act_lot,
    amount_field,
    fields_of,
    is_act,
    lot_number,
    lots_in,
    names_act,
    place,
    region_of,
    wants_advance,
)


@pytest.mark.parametrize(
    ("label", "fields"),
    [
        ("Nom commercial et dénomination sociale", ("name",)),
        ("engage la société", ("name",)),
        ("Agissant au nom et pour le compte de", ("name",)),
        (
            "Agissant au nom et pour le compte de la Société (intitulé complet et forme juridique)",
            ("name", "legal_form"),
        ),
        ("Raison sociale :", ("name",)),
        ("M / Mme", ("signer",)),
        ("Je soussigné : M", ("signer",)),
        ("M / Mme (Nom et prénoms)", ("signer",)),
        ("Représentant légal (NOM, Prénom)", ("signer",)),
        ("Nom, prénom et qualité du signataire (*)", ("signer", "role")),
        ("Agissant en qualité de", ("role",)),
        ("REPRESENTÉ PAR** :", ("signer", "role")),
        ("Prénom :", ("first_name",)),
        ("Au capital de", ("capital",)),
        ("Adresse du siège social :", ("address",)),
        ("Ayant son siège à :", ("address",)),
        ("Domicilié à", ("address",)),
        ("Code postal :", ("postal_code",)),
        ("Bureau distributeur :", ("city",)),
        ("Adresse électronique 1", ("email",)),
        ("Courriel : (utilisé pour tout échange électronique)", ("email",)),
        ("Numéro de téléphone", ("phone",)),
        ("Numéro d'identification S.I.R.E.T. (1) :", ("siret",)),
        ("Numéro de SIRET de l'établissement exécutant la prestation", ("siret",)),
        ("Numéro d’immatriculation I.N.S.E.E", ("siren",)),
        ("Code d'activité  économique principale NAF (1) :", ("naf",)),
        ("SIRET / APE", ("siret", "naf")),
        ("Numéro de TVA intracommunautaire", ("vat",)),
        ("Numéro de TVA", ("vat",)),
        ("N° TVA :", ("vat",)),
        ("Numéro d'inscription au registre du commerce (1) (2) :", ("registry",)),
        ("Lot n°", ("lot",)),
    ],
)
def test_a_label_says_what_it_asks(label: str, fields: tuple[str, ...]) -> None:
    assert fields_of(label) == fields


@pytest.mark.parametrize(
    "label",
    [
        "IBAN",
        "Code banque",
        "Titulaire du compte",
        "Clé RIB",
        "N° de compte",
        "Compte ouvert à l’organisme bancaire :",
        "Domiciliation",
    ],
)
def test_the_bank_details_stay_with_the_company(label: str) -> None:
    assert fields_of(label) == ("bank",)


@pytest.mark.parametrize(
    "label",
    [
        "A",
        "Le",
        "Lieu et date de signature",
        "Signature",
        "Cachet et signature :",
        "Fait en un seul original à",
    ],
)
def test_so_do_the_place_the_date_and_the_signature(label: str) -> None:
    assert fields_of(label) == ("sign",)


@pytest.mark.parametrize(
    "label",
    [
        "Télécopie",
        "Adresse du siège social (si différent)",
        "ou au répertoire des métiers",
        "Siret Facturation (si différent)",
    ],
)
def test_what_is_only_said_when_it_exists_is_not_asked(label: str) -> None:
    assert fields_of(label) == ("skip",)


def test_an_unknown_label_is_not_guessed() -> None:
    assert fields_of("Le délai de livraison est de") == ()


@pytest.mark.parametrize(
    ("text", "region"),
    [
        ("Le signataire (Candidat individuel),", "alone"),
        (
            "C1 – Identification et signature du marché public en cas de titulaire individuel :",
            "alone",
        ),
        ("Prestataire individuel ou mandataire du groupement", "alone"),
        ("Contractant, se présentant seul", "alone"),
        ("m'engage sur la base de mon offre et pour mon propre compte ;", "person"),
        ("A. POUR LES ENTREPRISES INDIVIDUELLES", "person"),
        ("B. POUR LES SOCIETES", "company"),
        ("engage la société ........ sur la base de son offre ;", "company"),
        ("Le mandataire (en cas de groupement),", "group"),
        ("Co-traitant n°2 :", "group"),
        ("Nous soussignés,", "group"),
        ("C. POUR LES GROUPEMENTS", "group"),
        ("Compte(s) à créditer :", "bank"),
        ("1 - Identification de l'acheteur", "buyer"),
        ("ACCEPTATION DE L'OFFRE PAR LE POUVOIR ADJUDICATEUR", "buyer"),
        ("NANTISSEMENT OU CESSION DE CREANCES", "buyer"),
        ("Sous-traitance envisagée", "subcontract"),
        ("7 - Avance", "advance"),
        ("4 - Prix", "price"),
        ("2 - Identification du co-contractant", "alone"),
        ("ARTICLE 2. CONTRACTANT", "alone"),
        ("2ème contractant", "group"),
        ("Représentant du titulaire durant l’exécution du marché", "contact"),
        ("Un long paragraphe " + "qui parle du groupement et de son mandataire " * 5, None),
        ("Nomenclature communautaire pertinente", None),
    ],
)
def test_a_heading_says_which_part_of_the_act_it_opens(text: str, region: str | None) -> None:
    assert region_of(text) == region


def _texts(plan, spots):  # type: ignore[no-untyped-def]
    return {spots[p.spot]: "+".join(p.fields) or f"? {p.ask}" for p in plan.places}


def _read(*rows):  # type: ignore[no-untyped-def]
    """« text » a passage, (label, name, what follows) a blank, [words, name] a box."""
    pieces, spots = [], []
    for row in rows:
        if isinstance(row, str):
            pieces.append(Piece(row))
            continue
        spots.append(row[1])
        if isinstance(row, tuple):
            pieces.append(Piece(row[0], blank=len(spots) - 1, right="".join(row[2:])))
        else:
            pieces.append(Piece(row[0], box=len(spots) - 1))
    return pieces, spots


AWS = (
    "2 - Identification du co-contractant",
    ["Le signataire (Candidat individuel),", "box alone"],
    ("M / Mme", "signer"),
    ("Agissant en qualité de", "role"),
    ["m'engage sur la base de mon offre et pour mon propre compte ;", "box person"],
    ("Nom commercial et dénomination sociale", "person name"),
    ("Numéro de SIRET", "person siret"),
    ["engage la société sur la base de son offre ;", "box company"],
    ("engage la société", "company in the sentence", " sur la base de son offre ;"),
    ("Nom commercial et dénomination sociale", "company name"),
    ("Numéro de SIRET", "company siret"),
    ["Le mandataire (en cas de groupement),", "box group"],
    ("M / Mme", "group signer"),
    ("Nom commercial et dénomination sociale", "group name"),
    "Co-traitant n°1 :",
    ("Nom commercial et dénomination sociale", "member name"),
)


def test_only_the_part_of_the_company_is_filled() -> None:
    pieces, spots = _read(*AWS)
    assert _texts(place(pieces, individual=False), spots) == {
        "signer": "signer",
        "role": "role",
        "company in the sentence": "name",
        "company name": "name",
        "company siret": "siret",
    }


def test_a_sole_trader_fills_the_part_of_a_person() -> None:
    pieces, spots = _read(*AWS)
    assert _texts(place(pieces, individual=True), spots) == {
        "signer": "signer",
        "role": "role",
        "person name": "name",
        "person siret": "siret",
    }


def test_the_boxes_say_which_answer_ticks_them() -> None:
    pieces, spots = _read(*AWS)
    plan = place(pieces, individual=False)
    assert {spots[b.spot]: (b.question, b.option) for b in plan.boxes} == {
        "box alone": (ALONE, ALONE_OPTIONS[0]),
        "box company": (ALONE, ALONE_OPTIONS[0]),
    }  # the part of a group is not filled: its box is left to the companies of the group


def test_blocks_repeated_without_a_title_are_other_companies() -> None:
    pieces, spots = _read(
        "Contractant",
        ("Raison sociale", "name"),
        ("SIRET", "siret"),
        ("Raison sociale", "second name"),
        ("SIRET", "second siret"),
        ("Adresse", "second address"),
    )
    assert _texts(place(pieces, individual=False), spots) == {"name": "name", "siret": "siret"}


def test_formulas_a_b_c_are_read_as_the_act_defines_them() -> None:
    pieces, spots = _read(
        "1.2 - Cocontractant",
        "Le contractant est une entreprise individuelle : utiliser la formule A",
        "Le contractant est une société (ou un groupement d'intérêt économique) : utiliser la "
        "formule B",
        "Le contractant est un groupement d'entrepreneurs : utiliser la formule C",
        "Formule A",
        ("M / Mme (Nom et prénoms)", "person"),
        "Formule B",
        ("M / Mme (Nom et prénoms)", "signer"),
        ("Au capital de", "capital"),
        "Formule C",
        ("M", "group"),
    )
    assert _texts(place(pieces, individual=False), spots) == {
        "signer": "signer",
        "capital": "capital",
    }


def test_the_signatory_is_written_again_where_the_act_is_signed() -> None:
    pieces, spots = _read(
        "Contractant, se présentant seul",
        ("Représentant légal (NOM, Prénom)", "signer"),
        "7 - Signature",
        ("Nom, prénom et qualité du signataire", "signature table"),
        ("Lieu et date de signature", "place"),
        ("Signature", "signature"),
        "ACCEPTATION DE L'OFFRE",
        ("Nom, prénom et qualité du signataire", "buyer"),
    )
    plan = place(pieces, individual=False)
    assert _texts(plan, spots) == {"signer": "signer", "signature table": "signer+role"}
    assert plan.left == ["sign"]


def test_a_name_and_a_first_name_asked_apart() -> None:
    pieces, spots = _read(
        "Signataire", ("Nom :", "last"), ("Prénom :", "first"), ("Qualité :", "role")
    )
    assert _texts(place(pieces, individual=False), spots) == {
        "last": "last_name",
        "first": "first_name",
        "role": "role",
    }


def test_a_blank_the_act_asks_in_its_own_words_is_a_question() -> None:
    pieces, _ = _read("Délais")
    pieces.append(
        Piece(
            "Le délai de livraison est de", blank=0, right="semaines à compter de la notification"
        )
    )
    plan = place(pieces, individual=False)
    assert [(p.fields, p.ask) for p in plan.places] == [
        ((), "Le délai de livraison est de … semaines à compter de la notification")
    ]


def test_the_contact_during_the_contract_is_asked_with_its_title() -> None:
    pieces, spots = _read(
        "Contractant, se présentant seul",
        ("Raison sociale", "name"),
        "Représentant du titulaire durant l’exécution du marché",
        ("NOM, Prénom", "contact"),
        ("Téléphone", "contact phone"),
    )
    assert _texts(place(pieces, individual=False), spots) == {
        "name": "name",
        "contact": "? Représentant du titulaire durant l’exécution du marché : NOM, Prénom",
        "contact phone": "? Représentant du titulaire durant l’exécution du marché : Téléphone",
    }


def test_nothing_is_written_where_only_a_colon_says_so_on_the_cover() -> None:
    pieces = [
        Piece("Adresse :", blank=0, weak=True),
        Piece("Contractant"),
        Piece("Raison sociale :", blank=1, weak=True),
        Piece("Objet :", blank=2, weak=True),
    ]
    plan = place(pieces, individual=False)
    assert [(p.spot, p.fields) for p in plan.places] == [(1, ("name",))]


def test_bank_details_are_told_not_asked() -> None:
    pieces, _ = _read("6 - Paiement", ("IBAN", "iban"), ("Au nom de :", "holder"))
    plan = place(pieces, individual=False)
    assert plan.places == []
    assert plan.left == ["bank"]


# ---------- the amount ----------


@pytest.mark.parametrize(
    ("label", "column", "field"),
    [
        ("Prix global et forfaitaire du lot", "Montant HT (€)", "ht"),
        ("Prix global et forfaitaire du lot", "TVA (€)", "vat_amount"),
        ("Prix global et forfaitaire du lot", "Montant TTC (€)", "ttc"),
        ("Montant global et forfaitaire hors TVA", "Montant en euros", "ht"),
        ("Taux de TVA (%)", "Montant en euros", "vat_rate"),
        ("Montant TVA incluse", "Montant en euros", "ttc"),
        ("Montant global TTC de la solution de base (en lettres)", "", "ttc_words"),
        ("Total", "Soit en toutes lettres (TTC)", "ttc_words"),
        ("Montant total H.T. annuel", "", "ht"),
        ("Montant total T.V.A.", "", "vat_amount"),
        ("Le délai de livraison est de", "", None),
        ("Numéro de TVA intracommunautaire", "", None),
    ],
)
def test_an_amount_is_known_by_its_label_and_its_column(
    label: str, column: str, field: str | None
) -> None:
    assert amount_field(label, column) == field


def _row(label: str, first: int, row: int, columns: tuple[str, ...]) -> list[Piece]:
    return [
        Piece(label, blank=first + i, column=c, table=1, row=row) for i, c in enumerate(columns)
    ]


COLUMNS = ("Montant HT", "Montant TVA", "Montant TTC")


def test_one_line_of_amounts_is_filled() -> None:
    plan = place([Piece("Prix du marché"), *_row("Prix global du lot", 0, 1, COLUMNS)], False)
    assert [p.fields for p in plan.places] == [("ht",), ("vat_amount",), ("ttc",)]
    assert not plan.yearly


def test_amounts_split_in_phases_are_left_to_the_company() -> None:
    plan = place(
        [
            Piece("4 - Prix"),
            *_row("Tranche ferme", 0, 1, COLUMNS),
            *_row("Tranche optionnelle", 3, 2, COLUMNS),
            *_row("Total", 6, 3, COLUMNS),
        ],
        False,
    )
    assert plan.places == []
    assert plan.left == ["amounts"]


def test_a_yearly_amount_is_said() -> None:
    plan = place([Piece("Montant du marché"), Piece("Montant total H.T. annuel", blank=0)], False)
    assert [p.fields for p in plan.places] == [("ht",)]
    assert plan.yearly


def test_the_amounts_of_a_group_or_a_subcontractor_are_not_the_offer() -> None:
    plan = place(
        [
            Piece("DECOMPOSITION EN CAS DE GROUPEMENT CONJOINT"),
            Piece("Mandataire", blank=0, column="Montant HT", table=1, row=1),
            Piece("Sous-traitance envisagée"),
            Piece("Nature de la prestation", blank=1, column="Montant € HT", table=2, row=1),
        ],
        False,
    )
    assert plan.places == []


# ---------- boxes that commit the company ----------


@pytest.mark.parametrize(
    ("question", "option", "wants"),
    [
        ("Je renonce au bénéfice de l'avance :", "Non", True),
        ("Je renonce au bénéfice de l'avance :", "Oui", False),
        ("Le candidat demande à bénéficier de l'avance", "OUI", True),
        ("Avance", "Refuse de percevoir l'avance forfaitaire prévue", False),
        ("Avance", "Ne refuse pas de percevoir l'avance forfaitaire prévue", True),
        ("Avance", "Nous souhaitons bénéficier de l’avance.", True),
        ("Avance", "Nous ne souhaitons pas bénéficier de l’avance.", False),
        ("Avance", "je ne renonce pas au bénéfice de l’avance forfaitaire", True),
        ("Avance", "je renonce", False),
        ("Avance", "Accepte", True),
        ("Avance", "Refuse l’avance", False),
        ("Avance", "un compte unique ouvert au nom du mandataire", None),
    ],
)
def test_the_box_of_the_advance_is_read_in_the_words_of_the_act(
    question: str, option: str, wants: bool | None
) -> None:
    assert wants_advance(question, option) is wants


def test_the_advance_the_sme_and_the_lot_have_their_question() -> None:
    pieces, _ = _read(
        ["Lot n° 1 - petites citadines", "lot 1"],
        ["Lot n° 2 - compacte", "lot 2"],
        "Contractant, se présentant seul",
        "PME ?",
        ["Oui", "sme yes"],
        ["Non", "sme no"],
        "7 - Avance",
        "Le candidat renonce au bénéfice de l'avance (cocher la case correspondante) :",
        ["NON", "keeps it"],
        ["OUI", "gives it up"],
        ["Nous nous impliquons dans l'insertion", "other"],
    )
    plan = place(pieces, individual=False)
    assert [(b.question, b.option) for b in plan.boxes] == [
        (LOT, "1"),
        (LOT, "2"),
        (SME, "Oui"),
        (SME, "Non"),
        (ADVANCE, "Recevoir l'avance"),
        (ADVANCE, "Renoncer à l'avance"),
    ]
    assert plan.other_boxes == ["Nous nous impliquons dans l'insertion"]


# ---------- which file is the act ----------


@pytest.mark.parametrize(
    ("path", "act"),
    [
        ("DCE/26M28-AE.docx", True),
        ("Acte d Engagement.doc", True),
        ("Lot 1/AE_2026135GMP1.docx", True),
        ("ATTRI1.docx", True),
        ("AE valant CCAP.pdf", True),
        ("2027 - AE - Annexe 3 - Dotation en personnels.docx", False),
        ("2026_LOT_5_AE_Anx1_DPGF.xlsx", False),
        ("Annexe 1 à l'acte d'engagement.docx", False),
        ("AE.xlsx", False),
        ("CCTP.docx", False),
    ],
)
def test_the_act_is_known_by_its_name(path: str, act: bool) -> None:
    assert names_act(path) is act


@pytest.mark.parametrize(
    ("path", "lot"),
    [
        ("AE Lot 3.docx", "3"),
        ("Lot 1_Est/AE_2026.docx", "1"),
        ("lot n°04 - DPGF.xlsx", "4"),
        ("AE.docx", None),
        ("Lot 2 : vitrerie", "2"),
    ],
)
def test_the_lot_of_a_file(path: str, lot: str | None) -> None:
    assert lot_number(path) == lot


def test_what_follows_the_acceptance_of_the_buyer_is_not_for_the_company() -> None:
    pieces, spots = _read(
        "Contractant, se présentant seul",
        ("Raison sociale", "name"),
        "NANTISSEMENT OU CESSION DE CREANCES",
        ["La totalité du marché", "pledge"],
        "Montant du marché",
        ("dont le montant est de", "amount"),
        "Le titulaire",
        ("Montant TTC", "ttc"),
    )
    plan = place(pieces, individual=False)
    assert _texts(plan, spots) == {"name": "name"}
    assert (plan.boxes, plan.other_boxes, plan.left) == ([], [], [])


def test_the_titles_of_a_table_do_not_open_another_part() -> None:
    pieces = [
        Piece("SOUS-TRAITANCE ENVISAGEE"),
        Piece("Nature de la prestation", cell=True),
        Piece("Montant € HT", cell=True),
        Piece("Montant € HT", blank=0, table=1, row=1),
        Piece("DESIGNATION DU COMPTE A CREDITER"),
        Piece("Titulaire", cell=True),
        Piece("Titulaire", blank=1, table=2, row=1),
    ]
    plan = place(pieces, individual=False)
    assert (plan.places, plan.left) == ([], ["bank"])


def test_an_empty_cell_is_a_box_only_before_a_choice() -> None:
    plan = place(
        [
            Piece("Identification du cocontractant"),
            Piece("Agissant en tant que prestataire unique", box=0, weak=True),
            Piece(
                "Remplissez ce cadre si vous répondez en tant que titulaire unique",
                box=1,
                weak=True,
            ),
            Piece("Nom et prénom", box=2, weak=True),
        ],
        individual=False,
    )
    assert [b.spot for b in plan.boxes] == [0]
    assert plan.other_boxes == []


def test_a_table_to_fill_line_by_line_is_told_not_asked_cell_by_cell() -> None:
    pieces = [
        Piece("Identification du contractant"),
        Piece("9 - Personne(s) physique(s) affectée(s) à la mission"),
        Piece("Chef de projet", blank=0, column="Nom Prénom", table=1, row=1),
        Piece("Chef de projet", blank=1, column="Téléphone", table=1, row=1),
        Piece("Suppléant", blank=2, column="Nom Prénom", table=1, row=2),
        Piece("Suppléant", blank=3, column="Téléphone", table=1, row=2),
    ]
    plan = place(pieces, individual=False)
    assert plan.places == []
    assert plan.tables == ["9 - Personne(s) physique(s) affectée(s) à la mission"]


def test_a_box_of_the_company_leaves_the_part_of_a_group() -> None:
    pieces, spots = _read(
        "Acheteur public",
        "Contractant",
        ["Agissant en mon nom personnel :", "person"],
        ["Je suis le mandataire du groupement conjoint", "leader"],
        ["Agissant pour le nom et pour le compte de la société :", "company"],
    )
    pieces.append(
        Piece("Agissant pour le nom et pour le compte de la société :", blank=3, weak=True)
    )
    for i, label in enumerate(
        (
            "Nom de la société",
            "Immatriculée à l'INSEE sous le n° SIRET",
            "Inscrite au Registre du Commerce et des Sociétés de",
            "Sous le n°",
        )
    ):
        pieces.append(Piece(label, blank=4 + i))
    plan = place(pieces, individual=False)
    assert [(p.spot, p.fields) for p in plan.places] == [
        (4, ("name",)),
        (5, ("siret",)),
        (6, ("registry",)),
    ]
    assert [spots[b.spot] for b in plan.boxes] == ["company"]


def test_a_choice_naming_the_buyer_does_not_close_the_company_s_part() -> None:
    pieces, spots = _read(
        "Acheteur public",
        ["Signant pour le compte de la société", "company"],
        ["Signant pour le compte de la personne publique", "buyer"],
        ["Agissant en tant que prestataire unique", "alone"],
        ("Raison sociale", "name"),
    )
    plan = place(pieces, individual=False)
    assert [spots[b.spot] for b in plan.boxes] == ["company", "alone"]
    assert _texts(plan, spots) == {"name": "name"}


def test_the_question_of_the_advance_may_be_two_lines_above() -> None:
    pieces, _ = _read(
        "Je renonce au bénéfice de l'avance :",
        "Candidat individuel ou co-traitant 1 (mandataire)",
        ["Oui", "yes"],
        ["Non", "no"],
    )
    plan = place(pieces, individual=False)
    assert [b.option for b in plan.boxes] == ["Renoncer à l'avance", "Recevoir l'avance"]


def test_what_the_buyer_already_wrote_is_not_asked() -> None:
    pieces = [
        Piece("Délais"),
        Piece("Le délai d'exécution est de", blank=0, right="22 mois"),
        Piece("Nombre des reconductions", blank=1),
    ]
    assert place(pieces, individual=False).places == []


@pytest.mark.parametrize(
    ("text", "numbers"),
    [
        ("Lot 15 : nettoyage des locaux", {"15"}),
        ("Lot n° 04 - Vitrerie", {"4"}),
        ("lots 2 et 5", {"2", "5"}),
        ("Lot 2 : vitrerie\nLot 3 : 120 m² de moquette", {"2", "3"}),
        ("15", {"15"}),
        ("Sans objet", set()),
        (None, set()),
    ],
)
def test_the_lots_a_text_names(text: str | None, numbers: set[str]) -> None:
    assert lots_in(text or "") == numbers


def test_the_lot_of_a_file_is_in_its_name_or_its_folder() -> None:
    assert act_lot("DCE lots 1 à 20/AE lot 3.docx") == "3"
    assert act_lot("Lot 15/AE.docx") == "15"
    assert act_lot("DCE/AE.docx") is None


def test_which_file_is_the_act() -> None:
    assert is_act("AE.docx", "ae", "filename", False)
    assert is_act("DCE/piece 3.docx", "ae", "content", False)
    assert not is_act("DCE/annexe 2.docx", "ae", "content", False)
    assert not is_act("AE.docx", "cctp", "filename", True)  # a person said what it is
    assert is_act("piece 3.pdf", "ae", "none", True)
    assert not is_act("AE.xlsx", "ae", "filename", False)


def test_the_unit_after_a_blank_says_which_amount_it_is() -> None:
    pieces = [
        Piece("Montant de la proposition"),
        Piece("MONTANT :", blank=0, right="€ HT"),
        Piece("TVA :", blank=1, right="% €"),
        Piece("TVA :", blank=2, right="€"),
        Piece("MONTANT :", blank=3, right="€ TTC"),
        Piece("Montant TVA (en lettres) :", blank=4),
    ]
    assert [p.fields for p in place(pieces, individual=False).places] == [
        ("ht",),
        ("vat_rate",),
        ("vat_amount",),
        ("ttc",),
        ("vat_words",),
    ]


def test_yes_or_no_beside_an_empty_cell_is_the_question_of_the_line() -> None:
    pieces = [
        Piece("IDENTIFICATION DU CANDIDAT"),
        Piece("RAISON SOCIALE :", blank=0),
        Piece("A LE STATUT DE PME : OUI - NON", blank=1),
    ]
    assert [p.fields for p in place(pieces, individual=False).places] == [("name",), ("sme",)]
