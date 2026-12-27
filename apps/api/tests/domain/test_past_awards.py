"""« Qui a gagné avant » (US-2.6, ADR-096): telling the previous contract from the buyer's
other contracts. The titles are those of real public notices."""

from datetime import date

import pytest

from app.domain.past_awards import (
    Award,
    Subject,
    Winner,
    clean_title,
    cpv_groups,
    ends_on,
    merge,
    same_contract,
    search_words,
    sort_awards,
    tidy,
)


def award(title: str, signed: str = "2022-12-30", **k: object) -> Award:
    values: dict[str, object] = {
        "source": "decp",
        "reference": title[:20],
        "title": title,
        "signed_on": date.fromisoformat(signed),
        "months": 48,
        "amount_cents": 32_347_700,
        "winners": (Winner("Propre Net", "55210055400013"),),
    }
    return Award(**{**values, **k})  # type: ignore[arg-type]


def subject(title: str, buyer: str = "Ville de Draveil", **k: object) -> Subject:
    values: dict[str, object] = {
        "title": title,
        "buyer_name": buyer,
        "cpv_codes": ("90911200",),
        "published_on": date(2026, 12, 25),
    }
    return Subject(**{**values, **k})  # type: ignore[arg-type]


@pytest.mark.parametrize(
    ("notice", "buyer", "before"),
    [
        ("NETTOYAGE DES LOCAUX", "SDIS 60", "18 SF 37 -Lot 1 Nettoyage des locaux"),
        (
            "Nettoyage écoresponsable des locaux et de la vitrerie des bâtiments communaux",
            "Commune de Viroflay",
            "Nettoyage des locaux et de la vitrerie dans les bâtiments communaux",
        ),
        (
            "PRESTATIONS DE NETTOYAGE DES LOCAUX ET DE LA VITRERIE SUR LES SITES DE LA VILLE",
            "Mairie de Chambray-lès-Tours",
            "LOT 3 : NETTOYAGE DES VITRES DES BATIMENTS",
        ),
        (  # typed too fast by the buyer
            "nettoyage des batements communaux",
            "Ville de Vineuil (41)",
            "lot 1:service de nettoyage et entretien des bâtiments communaux",
        ),
        (
            "PRESTATIONS DE NETOYAGE ET ENTRETIEN DES BATIMENTS COMMUNAUX DE LA VILLE",
            "Commune de Fourmies (59)",
            "Marché de prestations de services - Nettoyage et entretien des bâtiments communaux",
        ),
        (  # schools are buildings of the town
            "Nettoyage des bâtiments communaux",
            "Ville d'Ici",
            "LOT 2 NETTOYAGE DES ECOLES MATERNELLES",
        ),
        (
            "Ce marché porte sur des prestations de vidange et de nettoyage des colonnes urinoirs",
            "Ville de Rennes",
            "Prestation de vidange et nettoyage de colonnes urinoirs et d'uritrottoirs",
        ),
        (
            "PRESTATIONS DE NETTOYAGE DE PARKINGS",
            "MAIRIE DE CHAMONIX",
            "PRESTATIONS DE NETTOYAGE DES PARKINGS COUVERTS",
        ),
        (
            "Prestations de nettoyage des espaces publics du centre-ville",
            "Ville d'Avignon",
            "LOT 2 - PRESTATIONS DE NETTOYAGE DES ESPACES PUBLIC DU CENTRE-VILLE",
        ),
        (
            "Prestations d'entretien ménager et de nettoyage des bâtiments communaux",
            "Commune d'ARES",
            "ENTRETIEN MENAGER DE DIVERS BATIMENTS COMMUNAUX",
        ),
        (
            "Service de nettoyage et de vitrerie l’Institut national du service public (INSP)",
            "Institut national du service public",
            "Services de nettoyage des locaux et de la vitrerie de l'Ecole nationale",
        ),
        (
            "Prestations de nettoyage des bâtiments départementaux hors collèges",
            "Département de l'Essonne",
            "23_2680_1_01 Lot 1 sect Sud Prestations nettoyage entretien bât départ hors coll",
        ),
        (  # nothing said of what is cleaned: the buildings
            "PRESTATION DE NETTOYAGE DES SITES DU CROUS GRENOBLE ALPES",
            "Crous Grenoble Alpes",
            "Nettoyage de locaux appartenant au Crous Grenoble Alpes et services associés",
        ),
        (
            "Nettoyage des bâtiments départementaux",
            "Département de la Mayenne",
            "ENTRETIEN DES LOCAUX DU LABORATOIRE",
        ),
        (  # another trade: no list of subjects, the words themselves
            "Travaux de rénovation de l'éclairage public",
            "Ville d'Ici",
            "Rénovation de l'éclairage public et des feux",
        ),
    ],
)
def test_the_same_need_is_recognised(notice: str, buyer: str, before: str) -> None:
    assert same_contract(subject(notice, buyer), before)


@pytest.mark.parametrize(
    ("notice", "buyer", "other"),
    [
        (
            "Prestations de curage et de nettoyage des réseaux d'eaux usées",
            "MAIRIE DE MENTON",
            "Nettoyage des bâtiments communaux",
        ),
        (
            "Nettoyage et désinfection des réservoirs d'eau potable",
            "Semidao",
            "Prestation de nettoyage des locaux de la SEMIDAO",
        ),
        (
            "PRESTATIONS DE NETTOYAGE ET D'ENTRETIEN DES LOCAUX DE LA COLLECTIVITÉ",
            "Collectivité de Saint Martin (978)",
            "LOT 2 NETTOYAGE DES PLAGES",
        ),
        (
            "Prestation de nettoyage et d'entretien des bâtiments communaux",
            "VILLE DE GRANVILLE",
            "Nettoyage des toitures, terrasses et chéneaux des bâtiments publics",
        ),
        (
            "Nettoyage industriel du Centre de Valorisation des Déchets",
            "HAGANIS",
            "PRESTATIONS DE NETTOYAGE DES LOCAUX",
        ),
        (
            "Ramassage, nettoyage, décontamination et réparation d’articles textiles",
            "SDIS des Ardennes",
            "PRESTATIONS DE NETTOYAGE DES LOCAUX DU SDIS DES ARDENNES",
        ),
        (
            "Acquisition et la livraison de produits de nettoyage",
            "Ville d'Alès",
            "LOT 1- NETTOYAGE DE LOCAUX DE TYPE ADMINISTRATIF",
        ),
        (
            "Prestations de nettoyage des locaux et de la vitrerie",
            "Ville d'Ici",
            "Dératisation, désinsectisation et désinfection des bâtiments communaux",
        ),
        (
            "Prestations de nettoyage des locaux et de la vitrerie",
            "Ville d'Ici",
            "Balayage mécanique de la voirie",
        ),
        (
            "Prestations de nettoyage des locaux et de la vitrerie",
            "Ville d'Ici",
            "Entretien des espaces verts des bâtiments communaux",
        ),
        (
            "Accord-cadre pour le nettoyage et l'entretien des équipements sportifs",
            "VILLE DE SAINT-DENIS",
            "NETTOYAGE ET ENTRETIEN DES ETABLISSEMENTS DE LA PETITE ENFANCE",
        ),
        (
            "Prestations de nettoyage des bâtiments départementaux hors collèges",
            "Département de l'Essonne",
            "Prestations de nettoyage et d'entretien général des collèges publics",
        ),
        (
            "Nettoyage des locaux de la collectivité",
            "Collectivité de Saint Martin (978)",
            "COVID-19 : DESINFECTION DES ETABLISSEMENTS SCOLAIRES ET DES LOCAUX",
        ),
        (
            "Prestations de restauration, d'entretien et de nettoyage des Espaces Naturels",
            "Conseil Départemental de la Gironde",
            "Nettoyage des locaux des bâtiments du Département",
        ),
        (  # nobody knows what this one is about: it is not said to be the same
            "Nettoyage des locaux de la collectivité",
            "Collectivité de Saint Martin (978)",
            "LOT 1 NETTOYAGE DES MARCHES, DES KIOSQUES ET DES ABORDS",
        ),
        (
            "Travaux De Nettoyage Et D'Impermeabilisation Des Toits De L'Ehpad",
            "Centre Hospitalier Annecy Genevois",
            "PRESTATION DE BIONETTOYAGE",
        ),
        (
            "Travaux de rénovation de l'éclairage public",
            "Ville d'Ici",
            "Réfection de la toiture du gymnase",
        ),
    ],
)
def test_another_need_of_the_same_buyer_is_not(notice: str, buyer: str, other: str) -> None:
    assert not same_contract(subject(notice, buyer), other)


def test_what_a_notice_leaves_out_does_not_hide_what_it_asks() -> None:
    notice = subject(
        "Nettoyage des sanitaires publics de la Ville (hors sanitaires du Parc)", "Ville de Lyon"
    )
    assert same_contract(notice, "Nettoyage des sanitaires non surveillés et des fontaines")


def test_the_code_tells_the_trade_when_the_title_does_not() -> None:
    notice = subject("Prestations de nettoyage des salles de classe des écoles élémentaires")
    title = "LOT 01 - Ecoles secteur 1: Ecoles élémentaires de Bragelogne"
    assert not same_contract(notice, title)
    assert same_contract(notice, title, cpv="90919300")
    assert not same_contract(notice, title, cpv="45214200")


def test_the_name_of_the_buyer_says_nothing_of_the_need() -> None:
    notice = subject("Travaux de peinture pour la ville de Draveil", "VILLE DE DRAVEIL")
    assert not same_contract(notice, "Travaux d'étanchéité, ville de Draveil")


def test_a_contract_ends_after_its_months() -> None:
    assert ends_on(date(2022, 12, 30), 48) == date(2026, 12, 30)
    assert ends_on(date(2024, 8, 31), 6) == date(2025, 2, 28)
    assert ends_on(date(2024, 8, 31), None) is None
    assert ends_on(None, 48) is None


def test_the_contract_that_ends_now_comes_first_with_all_its_lots() -> None:
    lots = [
        award("Lot 1 Nettoyage des locaux", "2022-12-30"),
        award("Lot 2 Nettoyage des vitres", "2023-02-02", amount_cents=4_474_800),
    ]
    older = award("Nettoyage des locaux", "2018-12-07")
    pests = award("Dératisation des bâtiments", "2025-04-10")
    before, others = sort_awards(
        subject("NETTOYAGE DES LOCAUX ET DE LA VITRERIE"), [older, pests, *lots]
    )
    assert before == lots
    assert others == [older, pests]  # the same need first, then the most recent


def test_the_running_contract_beats_a_newer_one_already_over() -> None:
    running = award("Nettoyage des locaux", "2023-03-28", months=48)
    short = award("Nettoyage des locaux", "2024-06-01", months=1)
    before, others = sort_awards(subject("Nettoyage des locaux"), [short, running])
    assert (before, others) == ([running], [short])


def test_the_nearest_words_beat_a_newer_contract() -> None:
    notice = subject(
        "Prestations de nettoyage des sanitaires publics non surveillés", "Ville de Lyon"
    )
    nearest = award("Nettoyage de sanitaires non surveillés", "2024-08-12", months=43)
    newer = award("Nettoyage des sanitaires publics surveillés", "2026-04-16")
    assert sort_awards(notice, [newer, nearest]) == ([nearest], [newer])


def test_the_contract_that_ends_now_beats_one_that_has_years_to_run() -> None:
    ending = award("NETTOYAGE DES LOCAUX ET VITRERIE CD53", "2022-07-25")
    running = award("Entretien des locaux du laboratoire d'analyses", "2025-07-07")
    notice = subject("Nettoyage des bâtiments départementaux", "Département de la Mayenne")
    assert sort_awards(notice, [running, ending]) == ([ending], [running])


def test_a_contract_written_twice_by_the_ministry_is_shown_once() -> None:
    once = award("NETTOYAGE DES BÂTIMENTS COMMUNAUX", "2023-04-14")
    again = award("Nettoyage des batiments communaux.", "2023-04-14", reference="2")
    lot_1 = award("NETTOYAGE VITRES ECOLES 7E 8E L1", "2025-11-12")
    lot_2 = award("NETTOYAGE VITRES ECOLES 9E 10E L2", "2025-11-12")
    assert tidy([once, again, lot_1, lot_2]) == [once, lot_1, lot_2]


def test_titles_are_shown_without_the_marks_of_the_file() -> None:
    raw = "INX 2025_PFRAGE_Lot 05\\nPrestations de nettoyage<br />  des b\ufffdtiments"
    assert clean_title(raw) == "2025_PFRAGE_Lot 05 Prestations de nettoyage des b?timents"
    assert clean_title("NETTOYAGE  DES LOCAUX") == "NETTOYAGE DES LOCAUX"


def test_what_was_signed_after_the_notice_is_not_before() -> None:
    later = award("Nettoyage des locaux", "2027-01-15")
    before, others = sort_awards(subject("Nettoyage des locaux"), [later])
    assert (before, others) == ([], [])


def test_only_other_contracts_are_said_to_be_others() -> None:
    pests = award("Dératisation des bâtiments", "2025-04-10")
    assert sort_awards(subject("Nettoyage des locaux"), [pests]) == ([], [pests])


def test_the_same_contract_read_in_both_lists_is_shown_once() -> None:
    signed = award("Nettoyage des locaux", "2023-04-14", offers=None)
    published = award(
        "PRESTATIONS DE NETTOYAGE ET ENTRETIEN DES LOCAUX",
        "2023-04-05",
        source="boamp",
        reference="23-62614",
        winners=(Winner("PROPRE NET", None),),
        offers=6,
        months=None,
    )
    [one] = merge([signed], [published])
    assert (one.source, one.months, one.offers) == ("decp", 48, 6)


def test_another_lot_won_the_same_day_by_the_same_company_stays() -> None:
    first = award("Lot 1 Nettoyage des locaux", "2023-04-14")
    second = award(
        "Lot 2 Nettoyage des vitres",
        "2023-04-05",
        source="boamp",
        amount_cents=4_668_012,
        winners=(Winner("Propre Net", None),),
    )
    assert merge([first], [second]) == [first, second]


def test_an_amount_that_differs_by_a_rounding_is_the_same() -> None:
    first = award("Nettoyage des locaux", "2023-04-14", amount_cents=29_064_804)
    second = award("Nettoyage", "2023-04-05", source="boamp", amount_cents=29_064_800, winners=())
    assert merge([first], [second]) == [first]


def test_what_is_asked_to_the_sources() -> None:
    assert cpv_groups(("90911200", "90911300", "90610000", "45310000")) == ("909", "906", "453")
    assert cpv_groups(()) == ()
    assert "nettoyage" in search_words("Marché de propreté des locaux", "Ville d'Ici")
    assert search_words("Travaux de rénovation de l'éclairage public", "Ville d'Ici") == (
        "renovation",
        "eclairage",
    )


@pytest.mark.parametrize(
    ("buyer", "notice", "contract", "cpv"),
    [
        # building works are not the cleaning that was asked, even of the same roofs
        (
            "Centre Hospitalier Annecy Genevois",
            "Travaux De Nettoyage Et D'Impermeabilisation Des Toits De L'Ehpad De Baufort",
            "Réfection de la toiture de la blanchisserie de Meythet",
            "45261410",
        ),
        (
            "Métropole Aix Marseille Provence",
            "Prestation de nettoyage et entretien des locaux de la Métropole d'Aix-Marseille",
            (
                "Travaux de démolition et de reconstruction de la médiathèque ludothèque "
                "d'Entressen à Istres - Lot 11 : Peinture - Nettoyage"
            ),
            None,
        ),
        # supplies are not the service, although the notice speaks of them too
        (
            "Conseil Départemental de l'Essonne",
            (
                "Prestations de nettoyage, entretien et hygiène des bâtiments départementaux "
                "incluant les fournitures sanitaires et les consommables"
            ),
            "Acquisition de produits d'entretien ménager et petits matériels",
            "39830000",
        ),
        # travellers' sites, not offices
        (
            "Rennes Métropole",
            "Prestations de nettoyage des locaux des espaces administratifs des Champs Libres",
            (
                "Rennes Métropole confie au prestataire la gestion, l'entretien des aires "
                "d'accueil gens du voyage et le ménage des bâtiments qui les composent"
            ),
            "79993100",
        ),
        # « parc Véhicules » is no park, a cleaning fountain cleans no garden
        (
            "Eurométropole de Strasbourg",
            "Location et maintenance de fontaines de nettoyage pour le service Parc Véhicules",
            "Jardin d'enfants / halte garderie Canardière. Nettoyage du jardin d'enfants",
            None,
        ),
    ],
)
def test_real_contracts_that_were_wrongly_taken(
    buyer: str, notice: str, contract: str, cpv: str | None
) -> None:
    assert not same_contract(Subject(notice, buyer), contract, cpv)


def test_supplies_come_before_supplies() -> None:
    subject = Subject("Acquisition de produits de nettoyage pour l'entretien de la voirie")
    assert same_contract(subject, "Acquisition et livraison de produits d'entretien", "39830000")


def test_two_rentals_are_not_the_same_need() -> None:
    subject = Subject("Location et maintenance de fontaines de nettoyage pour le parc Véhicules")
    assert not same_contract(subject, "Location d'engins de travaux publics")
