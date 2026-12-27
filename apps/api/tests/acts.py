"""A made-up « acte d'engagement », in the shape real buyers use (ADR-098)."""

import io

from docx import Document
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen.canvas import Canvas

from app.exports.commitment_fill import Facts, Price

BUYER = "Hôpital Exemple"
FACTS = Facts(
    name="NET EXEMPLE",
    siret="123 456 789 00012",
    siren="123 456 789",
    legal_form="SARL",
    address_line="4 rue des Lilas",
    postal_code="44000",
    city="Nantes",
    phone="02 40 00 00 00",
    email="contact@net-exemple.fr",
    naf="81.21Z",
    vat_number="FR12 123456789",
    capital="10 000 €",
    registry="RCS Nantes 123 456 789",
    signatory_name="Camille MARTIN",
    signatory_role="Gérante",
    vat_bp=2000,
    price=Price(4_825_050, "DPGF.xlsx"),
)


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


def act_pdf(pages: int = 3) -> bytes:
    """The same kind of act in PDF: the part of the company goes on from one page to the next, and
    each page ends with the words of the buyer."""
    out = io.BytesIO()
    c = Canvas(out, pagesize=A4)

    def foot(number: int) -> None:
        c.setFont("Helvetica", 8)
        c.drawString(60, 40, f"Notification du marché - Page {number} sur {pages}")
        c.showPage()

    def lines(y: float, *texts: str) -> float:
        c.setFont("Helvetica", 10)
        for text in texts:
            c.drawString(60, y, text)
            y -= 22
        return y

    def cells(y: float, *labels: str) -> float:
        c.setFont("Helvetica", 10)
        for label in labels:
            c.rect(60, y - 6, 200, 20)
            c.rect(260, y - 6, 260, 20)
            c.drawString(64, y, label)
            y -= 20
        return y - 16

    y = lines(
        780, "ACTE D'ENGAGEMENT", f"Pouvoir adjudicateur : {BUYER}", "Article 1 - Contractant"
    )
    c.rect(60, y - 1, 9, 9)
    c.drawString(76, y, "Le candidat se présentant seul")
    y = lines(y - 22, f"engage la société {'.' * 60} sur la base de son offre,", "Courriel :")
    cells(y - 10, "Forme juridique", "Capital social", "Adresse du siège social", "Numéro SIRET")
    foot(1)
    y = cells(780, "Code APE", "Téléphone")
    lines(
        y,
        "Article 2 - Prix",
        f"Montant hors TVA : {'.' * 40} €",
        f"Taux de la TVA : {'.' * 12} %",
        f"Montant TTC (en lettres) : {'.' * 60}",
        "Signature du candidat",
        f"Fait à {'.' * 30}, le {'.' * 20}",
    )
    foot(2)
    for number in range(3, pages + 1):
        lines(780, "Annexe : conditions du marché", "Le marché dure douze mois.")
        foot(number)
    c.save()
    return out.getvalue()
