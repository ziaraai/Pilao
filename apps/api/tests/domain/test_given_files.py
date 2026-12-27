"""What a file given to the assistant looks like (ADR-085): its name, then its first lines."""

import pytest

from app.domain.given_files import seen


@pytest.mark.parametrize(
    ("name", "text", "place", "kind"),
    [
        ("Devis Dupont.pdf", "", "quote", None),
        ("scan001.pdf", "ECO NETTOYAGE\nDEVIS N° EG-2025-041\nClient : Syndic", "quote", None),
        ("Attestation de vigilance.pdf", "", "vault", "urssaf_vigilance"),
        ("IMG_2041.jpg", "URSSAF\nAttestation de vigilance\nArticle L.243-15", "vault",
         "urssaf_vigilance"),
        ("doc.pdf", "GREFFE DU TRIBUNAL\nExtrait Kbis", "vault", "kbis"),
        ("attestation regularite fiscale 2026.pdf", "", "vault", "tax_compliance"),
        ("AXA.pdf", "ATTESTATION D'ASSURANCE\nResponsabilité civile professionnelle", "vault",
         "insurance_rc_pro"),
        ("decennale.pdf", "", "vault", "insurance_decennale"),
        ("SST Ana Silva.pdf", "", "vault", "person_certificate"),
        ("scan2.pdf", "CERTIFICAT DE SAUVETEUR SECOURISTE DU TRAVAIL\nAna Silva", "vault",
         "person_certificate"),
        ("CACES R489 Karim.jpg", "", "vault", "person_certificate"),
        ("Habilitation électrique B0.pdf", "", "vault", "person_certificate"),
        ("Attestation de formation travail en hauteur.pdf", "", "vault", "person_certificate"),
        ("CCTP lot 2.docx", "", "tender", "cctp"),
        ("DCE_25-114.zip", "", "tender", None),
        ("doc3.pdf", "Règlement de la consultation\nL'attestation de vigilance URSSAF est à fournir",
         "tender", "rc"),
        # « devis » is also how a buyer calls its price file
        ("DQE - devis quantitatif estimatif.xlsx", "", "tender", "dqe"),
        ("Mémoire technique 2025.docx", "", "library", "past_memoir"),
        ("fiche technique autolaveuse.pdf", "", "library", "technical_sheet"),
        ("FDS Sani Plus.pdf", "", "profile", "product"),
        ("scan3.pdf", "FICHE DE DONNÉES DE SÉCURITÉ\nSani Plus\nRèglement (CE) 1907/2006", "profile",
         "product"),
        ("CV Ana Silva.pdf", "", "profile", "person"),
        ("ana.docx", "Curriculum vitae\nAna Silva", "profile", "person"),
        ("IMG_3301.jpg", "Nilfisk SC351\nSerial No 1290\n230 V  50 Hz  370 W", "profile",
         "equipment"),
        ("facture edf.pdf", "Votre facture d'électricité\n230 V", None, None),
        # the Word with yellow boxes comes back, whatever its name
        ("CCTP rempli.docx", "Ne changez pas les questions : c'est grâce à elles que Pilao range "
         + "vos réponses.\nDevis", "form", None),
        ("photo.jpg", "", None, None),
        ("courrier.pdf", "Madame, Monsieur, nous vous confirmons notre rendez-vous", None, None),
        # what is only mentioned far below is not what the file is
        ("lettre.pdf", "Madame, Monsieur,\n" + "x " * 400 + "joindre votre extrait Kbis", None,
         None),
    ],
)  # fmt: skip
def test_what_a_file_looks_like(name: str, text: str, place: str | None, kind: str | None) -> None:
    found = seen(name, text)
    assert (found.place, found.kind) == (place, kind)
    assert bool(found.label) == (place is not None)
