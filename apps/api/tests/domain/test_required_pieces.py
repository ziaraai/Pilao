"""What each piece asked by the RC is for Pilao, and the state it is in (ADR-098)."""

import pytest

from app.domain.required_pieces import buyer_file, parts_of, worst


@pytest.mark.parametrize(
    ("name", "kinds"),
    [
        ("DC1 (lettre de candidature)", ("dc1",)),
        ("Formulaires DC1 et DC2 ou DUME", ("dc1", "dc2")),
        ("Lettre de candidature et habilitation du mandataire", ("dc1",)),
        ("Déclaration sur l'honneur de ne pas être interdit de soumissionner", ("dc1",)),
        (
            "Déclaration sur l'honneur d'être à jour de ses obligations fiscales et sociales",
            ("dc1",),
        ),
        ("Déclaration du candidat", ("dc2",)),
        ("Chiffre d'affaires global des trois derniers exercices", ("dc2",)),
        ("Acte d'engagement (AE) et ses annexes éventuelles", ("commitment",)),
        ("ATTRI1 complété", ("commitment",)),
        ("Bordereau des prix unitaires (BPU)", ("bpu",)),
        ("BPU et DQE complétés", ("bpu", "dqe")),
        ("Décomposition du prix global et forfaitaire", ("dpgf",)),
        ("Offre financière", ("prices",)),
        ("Mémoire technique décrivant les moyens humains et matériels, planning", ("memoir",)),
        ("Cadre de réponse technique", ("memoir",)),
        ("Effectifs moyens annuels des trois dernières années", ("staff_list",)),
        ("Liste du matériel et de l'outillage", ("equipment_list",)),
        ("Moyens humains et matériels", ("staff_list", "equipment_list")),
        ("Principales références de moins de trois ans", ("references_list",)),
        ("Planning prévisionnel d'exécution", ("planning",)),
        ("Attestation de vigilance URSSAF", ("vault",)),
        ("Attestation d'assurance responsabilité civile", ("vault",)),
        ("Certificat de qualification Qualipropre ou références équivalentes", ("vault",)),
        ("DUME", ("dume",)),
        ("DC4 en cas de sous-traitance", ("dc4",)),
        ("Attestation de visite", ("visit",)),
        ("RIB", ("bank",)),
        ("Relevé d'identité bancaire", ("bank",)),
        ("Pouvoir de la personne habilitée à engager le candidat", ("power",)),
        ("Copie du jugement en cas de redressement judiciaire", ("receivership",)),
        ("CCAP et CCTP acceptés sans modification", ("rules",)),
        ("Fiches techniques des produits", ("sheets",)),
        ("Fiches de données de sécurité (FDS)", ("sheets",)),
        ("CV des encadrants", ("cv",)),
        ("CV et attestations de formation du personnel", ("cv", "trainings")),
        ("Attestations SST en cours de validité", ("trainings",)),
        ("CACES et habilitations des agents", ("trainings",)),
        ("Échantillons", ("other",)),
    ],
)
def test_a_piece_is_known_by_its_name(name: str, kinds: tuple[str, ...]) -> None:
    assert parts_of(name, None) == kinds


def test_the_kind_read_in_the_dce_says_which_attestation_it_is() -> None:
    assert parts_of("Preuve de régularité", "tax_compliance") == ("vault",)
    # a form stays the form, whatever was declared of it
    assert parts_of("DC2 et qualifications", "qualification") == ("dc2",)


def test_the_form_of_the_buyer_is_found_in_the_dce() -> None:
    paths = [
        "DCE/RC.pdf",
        "DCE/Annexe 3 - Attestation de visite.docx",
        "DCE/Engagement developpement durable.pdf",
        "DCE/CCTP nettoyage.pdf",
    ]
    assert buyer_file("Attestation de visite signée", paths) == paths[1]
    assert buyer_file("Engagement « développement durable » complété et signé", paths) == paths[2]
    assert buyer_file("Fiches techniques des produits", paths) is None
    assert buyer_file("Nettoyage des vitres : échantillons", paths) is None


def test_a_piece_made_of_several_is_in_the_state_of_the_one_to_do_first() -> None:
    assert worst(["sign", "complete"]) == "complete"
    assert worst(["ready", "sign"]) == "sign"
    assert worst(["ready", "ready"]) == "ready"
    assert worst(["check", "fill"]) == "check"
    assert worst(["fill", "join"]) == "fill"
