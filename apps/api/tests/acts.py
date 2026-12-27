"""A made-up « acte d'engagement », in the shape real buyers use (ADR-098)."""

import io

from docx import Document

BUYER = "Hôpital Exemple"


def act_docx(lot: str | None = None, yearly: bool = False, amounts: bool = True) -> bytes:
    """Boxes, a table of labels, dots in sentences, amounts, bank details and signature."""
    doc = Document()
    doc.add_heading("ACTE D'ENGAGEMENT", level=0)
    doc.add_paragraph(f"Pouvoir adjudicateur : {BUYER}")
    doc.add_paragraph(f"Objet : nettoyage des locaux{f' - Lot n° {lot}' if lot else ''}")
    doc.add_heading("Article 1 - Contractant", level=1)
    doc.add_paragraph("☐ Le candidat, se présentant seul")
    doc.add_paragraph("M. ……………………… agissant en qualité de ……………………… ;")
    doc.add_paragraph("engage la société ……………………………………, sur la base de son offre ;")
    table = doc.add_table(rows=0, cols=2)
    for label in (
        "Forme juridique",
        "Capital social",
        "Adresse du siège social",
        "Téléphone",
        "Courriel",
        "Numéro SIRET",
        "Code APE",
        "N° de TVA intracommunautaire",
        "Inscription au registre du commerce (RCS)",
    ):
        table.add_row().cells[0].text = label
    doc.add_paragraph("☐ Le groupement solidaire, dont le mandataire est désigné ci-dessous")
    doc.add_paragraph("Raison sociale du mandataire : ……………………………")
    if amounts:
        doc.add_heading("Article 2 - Prix", level=1)
        doc.add_paragraph("Le montant annuel est de :" if yearly else "Le montant de l'offre est :")
        doc.add_paragraph("Montant hors TVA : …………………………… €")
        doc.add_paragraph("Taux de la TVA : ………… %")
        doc.add_paragraph("Montant de la TVA : …………………………… €")
        doc.add_paragraph("Montant TTC : …………………………… €")
        doc.add_paragraph("Montant TTC (en lettres) : ……………………………………………………")
    doc.add_heading("Article 3 - Délai", level=1)
    doc.add_paragraph("Délai d'intervention en cas d'urgence proposé : ……………… heures")
    doc.add_heading("Article 4 - Avance", level=1)
    doc.add_paragraph("Le titulaire refuse de percevoir l'avance :")
    doc.add_paragraph("☐ Oui")
    doc.add_paragraph("☐ Non")
    doc.add_heading("Article 5 - Paiement", level=1)
    doc.add_paragraph("IBAN : ……………………………………………")
    doc.add_paragraph("BIC : ………………………")
    doc.add_heading("Signature du candidat", level=1)
    doc.add_paragraph("Fait à ……………………, le ……………………")
    out = io.BytesIO()
    doc.save(out)
    return out.getvalue()


def lines_of(data: bytes) -> list[str]:
    doc = Document(io.BytesIO(data))
    rows = [" | ".join(c.text for c in row.cells) for t in doc.tables for row in t.rows]
    return [p.text for p in doc.paragraphs if p.text.strip()] + rows
