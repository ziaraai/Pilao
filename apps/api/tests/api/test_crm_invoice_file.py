"""The file of an issued invoice (lot 3, ADR-060): the Word, then the PDF/A-3 with its
Factur-X XML, made by the worker; a failure said and made again."""

from facturx import get_xml_from_pdf
from lxml import etree
from sqlalchemy.orm import Session

from app.exports.pdf import PdfUnavailable
from tests.api.crm_helpers import (
    ArchiveFake,
    Factory,
    billing_ready,
    crm_company,
    downloaded_invoice,
    invoice_client,
    issued,
    new_invoice,
)
from tests.conftest import FakeQueue, MemoryStorage, Outbox
from tests.exports.invoice_samples import NS


def test_the_issued_invoice_gets_its_factur_x(
    make_client: Factory, outbox: Outbox, db: Session, queue: FakeQueue, storage: MemoryStorage
) -> None:
    c = crm_company(make_client, outbox, db)
    billing_ready(c)
    inv = issued(c, new_invoice(c, invoice_client(c)))
    queue.drain_invoice_files(ArchiveFake())
    assert c.get(f"/crm/invoices/{inv['id']}").json()["file_status"] == "ready"
    pdf, name = downloaded_invoice(c, storage, str(inv["id"]), "pdf")
    assert name == f"Facture {inv['number']} - Résidence Les Tilleuls.pdf"
    _, xml = get_xml_from_pdf(pdf, check_xsd=True)
    root = etree.fromstring(xml)
    assert root.findtext(".//ram:GrandTotalAmount", namespaces=NS) == "175.00"
    assert root.findtext("rsm:ExchangedDocument/ram:ID", namespaces=NS) == inv["number"]
    word, word_name = downloaded_invoice(c, storage, str(inv["id"]), "docx")
    assert word.startswith(b"PK") and word_name.endswith(".docx")
    # « Voir » opens the same file in the reader (ADR-082)
    link = c.post(f"/crm/invoices/{inv['id']}/download", json={"format": "pdf"}).json()
    assert c.get(f"/files/{link['file_id']}/view").json()["shown"] == "pages"


def test_a_failed_pdf_is_said_and_made_again(
    make_client: Factory, outbox: Outbox, db: Session, queue: FakeQueue
) -> None:
    c = crm_company(make_client, outbox, db)
    billing_ready(c)
    inv = issued(c, new_invoice(c, invoice_client(c)))
    queue.drain_invoice_files(
        ArchiveFake(error=PdfUnavailable("LibreOffice n'est pas installé sur le serveur."))
    )
    out = c.get(f"/crm/invoices/{inv['id']}").json()
    assert out["file_status"] == "error" and "LibreOffice" in out["file_error"]
    assert c.post(f"/crm/invoices/{inv['id']}/download", json={"format": "pdf"}).status_code == 409
    assert c.post(f"/crm/invoices/{inv['id']}/file").json()["file_status"] == "making"
    queue.drain_invoice_files(ArchiveFake())
    assert c.get(f"/crm/invoices/{inv['id']}").json()["file_status"] == "ready"
    res = c.post(f"/crm/invoices/{inv['id']}/file")
    assert res.status_code == 409


def test_a_draft_has_no_file(make_client: Factory, outbox: Outbox, db: Session) -> None:
    c = crm_company(make_client, outbox, db)
    i = new_invoice(c, invoice_client(c))
    res = c.post(f"/crm/invoices/{i}/download", json={"format": "pdf"})
    assert res.status_code == 409 and res.json()["error"]["code"] == "not_ready"
    assert c.post(f"/crm/invoices/{i}/file").status_code == 409


def test_the_file_stays_in_its_company(
    make_client: Factory, outbox: Outbox, db: Session, queue: FakeQueue
) -> None:
    c = crm_company(make_client, outbox, db)
    billing_ready(c)
    inv = issued(c, new_invoice(c, invoice_client(c)))
    queue.drain_invoice_files(ArchiveFake())
    c2 = crm_company(make_client, outbox, db, n=2)
    assert c2.post(f"/crm/invoices/{inv['id']}/download", json={"format": "pdf"}).status_code == 404
    assert c2.post(f"/crm/invoices/{inv['id']}/file").status_code == 404
