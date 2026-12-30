"""« Devis et factures » (ADR-090): the settings of a company's documents, seen before they are
kept, and the drafts made again under another template."""

import io
import logging
import threading
import uuid
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from typing import Any

from PIL import Image
from sqlalchemy import inspect, select
from sqlalchemy.orm import Session

from app.core.errors import ApiError
from app.core.tenancy import scope_session
from app.db.models import AuditLog, Bid, Job, Organization, OrgBillingSettings, Quote, User
from app.documents import render
from app.domain.crm_billing import totals, vat_breakdown
from app.domain.memoir_layout import TEMPLATES as LOOKS
from app.domain.numbering import SERIES, Series
from app.domain.quote import QuoteRow, QuoteTable, fingerprint
from app.exports.commercial_docx import TEMPLATES, Look
from app.exports.invoice_docx import InvoiceDocData, build_invoice
from app.exports.memoir_docx import build_memoir
from app.exports.memoir_example import example
from app.exports.pdf import PdfConverter, PdfUnavailable
from app.exports.quote_docx import QuoteDocData, build_quote
from app.schemas.document_settings import (
    DocumentPreviewIn,
    DocumentSettingsIn,
    DocumentSettingsOut,
    SeriesIn,
    SeriesOut,
)
from app.services import credits, numbers, quotes
from app.services.crm_billing_settings import paris_today, settings_row
from app.services.document_look import quote_seller, template_of
from app.services.documents import load_logo
from app.storage.objects import ObjectStorage
from app.workers.queue import JobQueue

logger = logging.getLogger("pilao.document_settings")
PASSED = "Le numéro {number} est déjà donné : choisissez un numéro plus grand."
BUSY = "Un autre aperçu est en cours : réessayez dans quelques secondes."
NO_PREVIEW = "L'aperçu n'a pas pu être fait : réessayez."
_LOOK = ("doc_template", "doc_line_numbers", "doc_section_totals")
_one_preview = threading.Lock()  # LibreOffice is heavy: one at a time beside the pages


# ---------- reading ------------------------------------------------------------------------


def _series_out(db: Session, row: OrgBillingSettings, series: Series, year: int) -> SeriesOut:
    seq, number = numbers.upcoming(db, row, series, year)
    follows = None
    if series == "quote":
        typed, follows = quotes.following_number(db, row, year)
        number = typed or number
    return SeriesOut(
        prefix=numbers.prefix_of(row, series),
        next=seq,
        next_number=number,
        last_number=numbers.last_number(db, row, series, year),
        follows=follows,
    )


def settings_out(db: Session, org: Organization, row: OrgBillingSettings) -> DocumentSettingsOut:
    year = paris_today().year
    form = numbers.format_of(row)
    return DocumentSettingsOut(
        template=template_of(row.doc_template),
        line_numbers=row.doc_line_numbers,
        section_totals=row.doc_section_totals,
        number_year=form.year,
        number_digits=form.digits,
        number_separator=form.separator,
        quote=_series_out(db, row, "quote", year),
        invoice=_series_out(db, row, "invoice", year),
        credit=_series_out(db, row, "credit", year),
        order=_series_out(db, row, "order", year),
        contract=_series_out(db, row, "contract", year),
        quote_validity_days=row.quote_validity_days,
        quote_vat_bp=row.quote_vat_bp,
        quote_deposit_bp=row.quote_deposit_bp,
        quote_terms=row.quote_terms,
        payment_methods=row.payment_methods,
        vat_regime="franchise" if row.vat_regime == "franchise" else "normal",
        has_logo=org.logo_file_id is not None,
        brand_color=org.brand_color,
    )


def get_settings(db: Session, org: Organization) -> DocumentSettingsOut:
    return settings_out(db, org, settings_row(db, org.id))


# ---------- saving -------------------------------------------------------------------------


def save_settings(
    db: Session, user: User, org: Organization, data: DocumentSettingsIn, queue: JobQueue
) -> DocumentSettingsOut:
    credits.lock_org(db, org.id)  # no number is given meanwhile
    row = settings_row(db, org.id)
    if inspect(row).transient:
        db.add(row)
    look = tuple(getattr(row, name) for name in _LOOK)
    row.doc_template = data.template
    row.doc_line_numbers, row.doc_section_totals = data.line_numbers, data.section_totals
    row.number_year, row.number_digits = data.number_year, data.number_digits
    row.number_separator = data.number_separator
    row.quote_validity_days, row.quote_vat_bp = data.quote_validity_days, data.quote_vat_bp
    row.quote_deposit_bp, row.quote_terms = data.quote_deposit_bp, data.quote_terms
    row.payment_methods = data.payment_methods
    if data.quote.prefix != row.quote_prefix or data.quote.next is not None:
        row.quotes_from = datetime.now(UTC)  # the numbers typed before no longer lead
    year = paris_today().year
    for name in SERIES:
        asked = data.series(name)
        setattr(row, f"{name}_prefix", asked.prefix)
        if asked.next is None:
            continue
        last = numbers.last_of(db, row, name, year)
        if last is not None and asked.next <= last:
            number = numbers.last_number(db, row, name, year)
            raise ApiError(422, "number_passed", PASSED.format(number=number))
        numbers.set_start(row, name, year, asked.next)
    db.flush()
    db.add(
        AuditLog(
            org_id=org.id,
            user_id=user.id,
            action="update",
            entity="document_settings",
            entity_id=row.id,
            meta=data.model_dump(mode="json", exclude={"quote_terms", "payment_methods"}),
        )
    )
    db.commit()
    if look != tuple(getattr(row, name) for name in _LOOK):
        try:
            queue.enqueue_restyle_quotes(org.id)
        except Exception:  # Redis down: the drafts take the new look at their next change
            logger.exception("could not enqueue the drafts of %s", org.id)
    return settings_out(db, org, row)


# ---------- seeing it before ---------------------------------------------------------------

_CLIENT = {
    "name": "Client exemple",
    "address_line": "10 rue de la République",
    "postal_code": "69001",
    "city": "Lyon",
}
_LINES: tuple[tuple[str, str, str, str, int], ...] = (
    ("Entretien courant", "Nettoyage des bureaux, 5 passages par semaine", "52", "passage", 9_500),
    ("Entretien courant", "Sanitaires et réassort des consommables", "12", "mois", 18_000),
    ("Vitrerie", "Vitres intérieures et extérieures", "240", "m²", 350),
    ("Vitrerie", "Remise en état avant ouverture", "1", "forfait", 45_000),
)


def _sample_quote(
    org: Organization, row: OrgBillingSettings, data: DocumentPreviewIn, look: Look, number: str
) -> QuoteDocData:
    rows = [
        QuoteRow(section, label, unit, Decimal(count), cents, int(Decimal(count) * cents))
        for section, label, count, unit, cents in _LINES
    ]
    franchise = row.vat_regime == "franchise"
    return QuoteDocData(
        number=number,
        issued=paris_today(),
        validity_days=data.quote_validity_days,
        vat_bp=0 if franchise else data.quote_vat_bp,
        seller=quote_seller(org, row),
        buyer={**_CLIENT, "address": ["10 rue de la République", "69001 Lyon"]},
        subject="Entretien des bureaux",
        reference=None,
        inclusions=[],
        table=QuoteTable(rows, [], sum(r.total_cents or 0 for r in rows), 0),
        look=look,
        client_file=False,
        franchise=franchise,
        deposit_bp=data.quote_deposit_bp,
        terms=data.quote_terms,
        payment_methods=data.payment_methods,
    )


def _sample_invoice(
    org: Organization, row: OrgBillingSettings, data: DocumentPreviewIn, look: Look, number: str
) -> InvoiceDocData:
    rate = 0 if row.vat_regime == "franchise" else 2000
    lines: list[Any] = [
        {"label": label, "quantity": count, "unit": unit, "price_cents": cents, "vat_bp": rate}
        for _, label, count, unit, cents in _LINES
    ]
    ht, vat, ttc = totals(lines)
    today = paris_today()
    return InvoiceDocData(
        number=number,
        credit=False,
        issued=today,
        due=today + timedelta(days=row.payment_days),
        period=(date(today.year, today.month, 1), today),
        title="Entretien des bureaux",
        seller=quote_seller(org, row),
        buyer={**_CLIENT, "kind": "company", "siren": "000000000"},
        terms={
            "penalty_text": row.penalty_text,
            "vat_regime": row.vat_regime,
            "vat_on_debits": row.vat_on_debits,
            "footer": row.footer,
            "payment_methods": data.payment_methods,
            "indemnity": True,
        },
        credited=None,
        lines=lines,
        vat=vat_breakdown(lines),
        total_ht_cents=ht,
        total_vat_cents=vat,
        total_ttc_cents=ttc,
        note=None,
        engagement_number=None,
        service_code=None,
        reverse_charge=False,
        look=look,
    )


def preview(
    db: Session,
    org: Organization,
    data: DocumentPreviewIn,
    storage: ObjectStorage,
    converter: PdfConverter,
) -> bytes:
    """The first page of an example, with the company's identity, logo and colour: a picture.
    Nothing is saved."""
    row = settings_row(db, org.id)
    look = Look(
        template=data.template,
        color=org.brand_color,
        logo=load_logo(db, org, storage),
        line_numbers=data.line_numbers,
        section_totals=data.section_totals,
    )
    asked, year = data.series(data.kind), paris_today().year
    seq = asked.next or numbers.upcoming(db, row, data.kind, year)[0]
    number = data.number_format().write(asked.prefix, year, seq)
    if data.kind == "quote":
        docx = build_quote(_sample_quote(org, row, data, look, number)).to_bytes()
    else:
        docx = build_invoice(_sample_invoice(org, row, data, look, number)).to_bytes()
    db.rollback()  # the connection is given back while LibreOffice works
    if not _one_preview.acquire(timeout=20):
        raise ApiError(503, "busy", BUSY)
    try:
        return render.draw(io.BytesIO(converter.convert(docx)), 1)
    except (PdfUnavailable, render.Busy, render.Unreadable) as exc:
        logger.warning("no preview: %s", exc)
        raise ApiError(503, "no_preview", NO_PREVIEW) from exc
    finally:
        _one_preview.release()


def example_pictures(converter: PdfConverter) -> dict[str, bytes]:
    """The quote of an example company under each template, small: the pictures of the choice."""
    org = Organization(
        name="Exemple Propreté",
        legal_form="SAS",
        siret="12345678900012",
        address_line="12 rue des Lilas",
        postal_code="69003",
        city="Lyon",
        contact_email="contact@exemple.fr",
        phone="04 00 00 00 00",
    )
    row = OrgBillingSettings(vat_regime="normal", capital="10 000 €", vat_on_debits=False)
    out: dict[str, bytes] = {}
    for template in TEMPLATES:
        data = DocumentPreviewIn(
            template=template,
            quote=SeriesIn(prefix="D"),
            invoice=SeriesIn(prefix="F"),
            credit=SeriesIn(prefix="AV"),
            order=SeriesIn(prefix="BC"),
            contract=SeriesIn(prefix="C"),
            quote_deposit_bp=3000,
        )
        look = Look(template=template, color="#1f4e79")
        number = data.number_format().write("D", paris_today().year, 1)
        docx = build_quote(_sample_quote(org, row, data, look, number)).to_bytes()
        out[template] = _small(render.draw(io.BytesIO(converter.convert(docx)), 1))
    return out


def memoir_pictures(converter: PdfConverter) -> dict[str, bytes]:
    """Each look of the memoir (ADR-108): its first page, and a page of its text beside."""
    out: dict[str, bytes] = {}
    for template in LOOKS:
        pdf = converter.convert(build_memoir(example(template)).to_bytes())
        text_page = 2 if template == "compact" else 4
        both = [Image.open(io.BytesIO(render.draw(io.BytesIO(pdf), n))) for n in (1, text_page)]
        sheet = Image.new("RGB", (both[0].width + both[1].width + 40, both[0].height), "#e2e8f0")
        sheet.paste(both[0], (0, 0))
        sheet.paste(both[1], (both[0].width + 40, 0))
        kept = io.BytesIO()
        sheet.save(kept, "PNG")
        out[f"memoire-{template}"] = _small(kept.getvalue(), 760)
    return out


def _small(picture: bytes, width: int = 620) -> bytes:
    with Image.open(io.BytesIO(picture)) as image:
        size = (width, round(image.height * width / image.width))
        kept = io.BytesIO()
        image.convert("RGB").resize(size, Image.Resampling.LANCZOS).save(kept, "WEBP", quality=82)
    return kept.getvalue()


# ---------- the drafts, under another template ----------------------------------------------


def restyle_quotes(
    db: Session, org_id: uuid.UUID, storage: ObjectStorage, converter: PdfConverter
) -> None:
    """The files of the quotes still in draft, made again; one whose prices moved since waits
    for its own « Mettre à jour ». A quote sent keeps the page the client has seen."""
    scope_session(db, org_id)
    drafts = select(Quote.id).where(
        Quote.org_id == org_id, Quote.stage == "draft", Quote.status == "ready"
    )
    for quote_id in db.scalars(drafts.order_by(Quote.updated_at.desc())).all():
        quote = db.get(Quote, quote_id, populate_existing=True, with_for_update=True)
        if quote is None or quote.stage != "draft" or quote.status != "ready":
            db.rollback()
            continue
        bid = db.get(Bid, quote.bid_id) if quote.bid_id else None
        table = quotes.table_of(db, quote, bid)
        blocked = bid is not None and quotes.blocking(db, bid) is not None
        if blocked or table is None or fingerprint(table) != quote.priced_hash:
            db.rollback()
            continue
        quote.status, quote.updated_at = "drafting", datetime.now(UTC)
        db.add(Job(kind=quotes.JOB_DRAFT, ref_id=quote.id, org_id=org_id, status="pending"))
        db.commit()
        quotes.run_draft_quote(db, quote_id, storage, converter, summarize=False)
