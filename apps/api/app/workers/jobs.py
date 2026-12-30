"""RQ entry points, run by the workers of app/workers/run.py."""

import logging
import uuid
from datetime import UTC, datetime
from typing import Literal, cast

from app.ai.embeddings import get_embedder
from app.core.email import get_mailer
from app.core.logging import configure_logging
from app.db.session import get_sessionmaker
from app.documents.ocr import get_ocr_engine
from app.exports.pdf import get_archive_converter, get_pdf_converter
from app.integrations.atexo import get_robot
from app.integrations.recherche_entreprises import get_company_directory
from app.services import quote_answers
from app.services.alerts import run_daily
from app.services.analysis_comments import run_review_point
from app.services.assistant.asker import Means
from app.services.assistant.talk import resume
from app.services.consultation_read import run_read_consultation
from app.services.crm_invoice_files import run_invoice_file
from app.services.crm_invoice_sources import prepare_contracts as prepare_contract_invoices
from app.services.crm_order_files import run_order_file
from app.services.crm_post import send_waiting
from app.services.crm_visits import plan_all as plan_crm_visits
from app.services.crm_visits import today as paris_today
from app.services.dce import run_process_dce
from app.services.dce_analysis import run_analyze_dce
from app.services.dce_retrieval import run_fetch, watch_dces
from app.services.document_reading import get_document_reader
from app.services.document_settings import restyle_quotes
from app.services.exports import run_export
from app.services.knowledge import run_index_document
from app.services.marker_fill import run_fill_marker
from app.services.memoir_comments import run_change_passage
from app.services.memoir_drafting import run_conformity, run_draft_section
from app.services.memoir_preparation import run_prepare_memoir
from app.services.memoir_review import run_review_memoir
from app.services.org_data import run_org_export
from app.services.past_award_searches import run as run_past_awards
from app.services.pricing import run_read_prices
from app.services.profile_prefill import run_profile_prefill
from app.services.profile_reads import run_read_sheet
from app.services.quote_import import run_import_quote
from app.services.quotes import run_draft_quote
from app.services.requests import dispatch
from app.services.requests.offers import quote_ready
from app.services.requests.reading import run_read_request
from app.services.stale_works import sweep_stale_works
from app.services.surfaces import run_read_surfaces
from app.services.tender_import import ALL_READERS, Source, run_import
from app.services.tender_import import run_all as import_tenders
from app.services.tenders import match_tenders, rematch_org, score_org
from app.services.vault import run_read_document
from app.storage.antivirus import get_scanner
from app.storage.objects import get_storage
from app.workers.host_gate import get_host_gate
from app.workers.queue import get_job_queue

configure_logging()


def index_document_job(doc_id: str) -> None:
    with get_sessionmaker()() as db:
        run_index_document(db, uuid.UUID(doc_id), get_storage(), get_embedder())


def read_compliance_document_job(doc_id: str) -> None:
    with get_sessionmaker()() as db:
        run_read_document(db, uuid.UUID(doc_id), get_storage(), get_document_reader())
        resume(db, uuid.UUID(doc_id), _means())  # given to the assistant (ADR-085)


def process_dce_job(version_id: str) -> None:
    with get_sessionmaker()() as db:
        run_process_dce(
            db,
            uuid.UUID(version_id),
            get_storage(),
            get_scanner(),
            get_ocr_engine(),
            queue=get_job_queue(),
            mailer=get_mailer(),
        )


def watch_dces_job() -> None:
    """Every morning: the DCE retrieved by the robot (spec « Récupération des DCE », § 4.3)."""
    with get_sessionmaker()() as db:
        watch_dces(
            db, get_robot(), get_job_queue(), get_mailer(), get_host_gate(), datetime.now(UTC)
        )


def fetch_dce_job(fetch_id: str) -> None:
    with get_sessionmaker()() as db:
        run_fetch(
            db,
            uuid.UUID(fetch_id),
            get_robot(),
            get_storage(),
            get_scanner(),
            get_job_queue(),
            get_host_gate(),
        )


def collect_dce_job(chain_id: str, until: str) -> None:
    """« Tous les DCE » (ADR-063): one DCE, then the chain queues itself again."""
    from app.integrations.boamp import BoampReader
    from app.services.dce_collect import run_step

    with get_sessionmaker()() as db:  # unscoped: notices are global
        run_step(
            db,
            uuid.UUID(chain_id),
            until,
            get_robot(),
            get_storage(),
            get_scanner(),
            get_job_queue(),
            get_host_gate(),
            BoampReader().references,
        )


def collect_dces_job() -> None:
    """Every evening: the DCE of the notices still open, by the robot, until 5:00 UTC."""
    from app.services.dce_collect import start_evening

    with get_sessionmaker()() as db:
        start_evening(db, get_job_queue())


def check_upload_job(upload_id: str) -> None:
    """A DCE sent in small parts (ADR-065)."""
    from app.services.dce_upload import run_check

    with get_sessionmaker()() as db:
        run_check(db, uuid.UUID(upload_id), get_storage(), get_scanner(), get_job_queue())


def purge_dce_uploads_job() -> None:
    from app.services.dce_upload import purge

    with get_sessionmaker()() as db:
        removed = purge(db, get_storage())
    if removed:
        logging.getLogger("pilao.dce_upload").info("%d DCE uploads closed", removed)


def share_dce_job(bid_id: str) -> None:
    """A DCE of « Tous les DCE » into one dossier (ADR-064)."""
    from app.services.dce_share import run_share

    with get_sessionmaker()() as db:
        run_share(db, uuid.UUID(bid_id), get_storage(), get_scanner(), get_job_queue())


def share_dces_job() -> None:
    """The dossiers that miss what Pilao has for them (ADR-064, ADR-067)."""
    from app.services.dce_share import catch_up

    with get_sessionmaker()() as db:
        asked = catch_up(db, get_job_queue())
    if asked:
        logging.getLogger("pilao.dce_share").info("DCE caught up in %d dossiers", asked)


def open_dces_job() -> None:
    """The DCE kept in one closed ZIP before ADR-067, a few at a time."""
    from app.services.admin.dce_pieces import open_waiting

    with get_sessionmaker()() as db:
        opened = open_waiting(db, get_storage(), get_scanner())
    if opened:
        logging.getLogger("pilao.dce_library").info("%d DCE opened", opened)


def complete_price_readings_job() -> None:
    """The price files read before ADR-107, a few at a time, until none is left."""
    from app.services.pricing import complete_old_readings

    with get_sessionmaker()() as db:
        done = complete_old_readings(db, get_storage())
    if done:
        logging.getLogger("pilao.pricing").info("%d price files completed", done)


def purge_dce_library_job() -> None:
    from app.services.dce_collect import purge

    with get_sessionmaker()() as db:
        removed = purge(db, get_storage())
    if removed:
        logging.getLogger("pilao.dce_collect").info("DCE library: %d files removed", removed)


def analyze_dce_job(analysis_id: str) -> None:
    with get_sessionmaker()() as db:
        run_analyze_dce(db, uuid.UUID(analysis_id))


def prepare_memoir_job(memoir_id: str) -> None:
    with get_sessionmaker()() as db:
        run_prepare_memoir(db, uuid.UUID(memoir_id), get_job_queue())


def draft_section_job(section_id: str) -> None:
    with get_sessionmaker()() as db:
        run_draft_section(db, uuid.UUID(section_id), get_embedder(), get_job_queue())


def conformity_job(memoir_id: str) -> None:
    with get_sessionmaker()() as db:
        run_conformity(db, uuid.UUID(memoir_id))


def review_memoir_job(memoir_id: str) -> None:
    with get_sessionmaker()() as db:
        run_review_memoir(db, uuid.UUID(memoir_id))


def export_job(document_id: str) -> None:
    with get_sessionmaker()() as db:
        run_export(db, uuid.UUID(document_id), get_storage(), get_pdf_converter())


def match_tenders_job(tender_ids: list[str]) -> None:
    with get_sessionmaker()() as db:  # unscoped: notices are matched for every company
        match_tenders(db, [uuid.UUID(i) for i in tender_ids], get_job_queue())


def rematch_org_job(org_id: str) -> None:
    with get_sessionmaker()() as db:
        rematch_org(db, uuid.UUID(org_id), get_job_queue())


def score_tenders_job(org_id: str) -> None:
    with get_sessionmaker()() as db:
        score_org(db, uuid.UUID(org_id), get_job_queue())


def import_tenders_job() -> None:
    """Every 2 hours (P3-01, P3-02): the enabled sources, since their last pass."""
    with get_sessionmaker()() as db:  # unscoped: notices are global
        import_tenders(db, get_mailer(), get_job_queue())


def daily_alerts_job() -> None:
    with get_sessionmaker()() as db:  # unscoped: every company
        run_daily(db, get_mailer(), storage=get_storage())


def org_export_job(request_id: str) -> None:
    with get_sessionmaker()() as db:
        run_org_export(db, uuid.UUID(request_id), get_storage())


def read_prices_job(sheet_id: str) -> None:
    with get_sessionmaker()() as db:
        run_read_prices(db, uuid.UUID(sheet_id), get_storage())
        resume(db, uuid.UUID(sheet_id), _means())  # asked to the assistant (ADR-084)


def _means() -> Means:
    """What the assistant acts with, in the worker."""
    return Means(
        get_job_queue(), get_mailer(), get_storage(), get_company_directory(), get_embedder()
    )


def import_quote_job(import_id: str) -> None:
    with get_sessionmaker()() as db:
        run_import_quote(db, uuid.UUID(import_id), get_storage())
        # given to the assistant (ADR-081): it goes on with what was asked of it
        resume(db, uuid.UUID(import_id), _means())


def read_sheet_job(read_id: str) -> None:
    with get_sessionmaker()() as db:
        run_read_sheet(db, uuid.UUID(read_id), get_storage())
        # given to the assistant (ADR-101): it goes on with what was asked of it
        resume(db, uuid.UUID(read_id), _means())


def read_request_job(request_id: str) -> None:
    with get_sessionmaker()() as db:
        run_read_request(db, uuid.UUID(request_id), get_storage())


def follow_request_job(request_id: str) -> None:
    with get_sessionmaker()() as db:  # unscoped: a request belongs to no company
        dispatch.follow(db, uuid.UUID(request_id), get_mailer(), get_job_queue())


def prepare_offer_job(offer_id: str) -> None:
    with get_sessionmaker()() as db:
        dispatch.prepare(db, uuid.UUID(offer_id), get_mailer())


def sweep_requests_job() -> None:
    """Every fifteen minutes (ADR-095): the delays, the ends, what the queue missed."""
    with get_sessionmaker()() as db:
        dispatch.sweep(db, get_mailer(), get_job_queue(), get_storage())


def read_consultation_job(read_id: str) -> None:
    with get_sessionmaker()() as db:
        run_read_consultation(db, uuid.UUID(read_id), get_job_queue())


def past_awards_job(kind: Literal["tender", "bid"], ref_id: str) -> None:
    with get_sessionmaker()() as db:  # unscoped: a notice belongs to no company
        run_past_awards(db, kind, uuid.UUID(ref_id))


def review_point_job(comment_id: str) -> None:
    with get_sessionmaker()() as db:
        run_review_point(db, uuid.UUID(comment_id))


def change_passage_job(comment_id: str) -> None:
    with get_sessionmaker()() as db:
        run_change_passage(db, uuid.UUID(comment_id))


def read_surfaces_job(read_id: str) -> None:
    with get_sessionmaker()() as db:
        run_read_surfaces(db, uuid.UUID(read_id))
        resume(db, uuid.UUID(read_id), _means())


def draft_quote_job(quote_id: str, summarize: bool) -> None:
    with get_sessionmaker()() as db:
        run_draft_quote(db, uuid.UUID(quote_id), get_storage(), get_pdf_converter(), summarize)
        send_waiting(db, "quote", uuid.UUID(quote_id), get_mailer(), get_storage())
        quote_ready(db, uuid.UUID(quote_id), get_mailer())


def quote_answer_job(link_id: str) -> None:
    """A client signed or refused a quote from its link (ADR-093)."""
    with get_sessionmaker()() as db:
        quote_answers.tell_answer(db, uuid.UUID(link_id), get_mailer(), get_storage())


def quote_question_job(question_id: str) -> None:
    with get_sessionmaker()() as db:
        quote_answers.tell_question(db, uuid.UUID(question_id), get_mailer())


def tell_quote_answers_job() -> None:
    """Every ten minutes (ADR-093): the notices that did not leave."""
    with get_sessionmaker()() as db:  # unscoped: every company
        quote_answers.sweep(db, get_mailer(), get_storage())


def restyle_quotes_job(org_id: str) -> None:
    """Another template (ADR-090): the files of the quotes still in draft, made again."""
    with get_sessionmaker()() as db:
        restyle_quotes(db, uuid.UUID(org_id), get_storage(), get_pdf_converter())


def invoice_file_job(invoice_id: str) -> None:
    """CRM (ADR-060): the Word and the Factur-X PDF of an issued invoice."""
    with get_sessionmaker()() as db:
        run_invoice_file(db, uuid.UUID(invoice_id), get_storage(), get_archive_converter())
        send_waiting(db, "invoice", uuid.UUID(invoice_id), get_mailer(), get_storage())


def order_file_job(order_id: str) -> None:
    """CRM (ADR-061): the Word and the PDF of a bon de commande."""
    with get_sessionmaker()() as db:
        run_order_file(db, uuid.UUID(order_id), get_storage(), get_pdf_converter())
        send_waiting(db, "order", uuid.UUID(order_id), get_mailer(), get_storage())


def fill_marker_job(fill_id: str) -> None:
    with get_sessionmaker()() as db:
        run_fill_marker(db, uuid.UUID(fill_id))


def profile_prefill_job(org_id: str) -> None:
    with get_sessionmaker()() as db:
        run_profile_prefill(db, uuid.UUID(org_id), get_storage())


def sweep_stale_works_job() -> None:
    """Every 15 minutes (lot 4): the works left for dead give their credits back."""
    with get_sessionmaker()() as db:  # unscoped: every company
        sweep_stale_works(db, get_job_queue())


def plan_visits_job() -> None:
    """Every night (ADR-059): the CRM contracts' visits of the 8 weeks to come."""
    with get_sessionmaker()() as db:  # unscoped: every company, scoped one at a time
        made = plan_crm_visits(db, paris_today())
    if made:
        logging.getLogger("pilao.crm").info("CRM visits planned: %s", made)


def prepare_invoices_job() -> None:
    """Every night (ADR-060): the drafts of the CRM contracts' periods fallen due."""
    with get_sessionmaker()() as db:  # unscoped: every company, scoped one at a time
        made = prepare_contract_invoices(db, paris_today())
    if made:
        logging.getLogger("pilao.crm").info("CRM contract invoices prepared: %s", made)


def import_source_job(source: str) -> None:
    """« Importer maintenant » (lot 5): one source, since its last pass."""
    with get_sessionmaker()() as db:  # unscoped: notices are global
        run_import(db, cast(Source, source), ALL_READERS[source](), get_mailer(), get_job_queue())


def poll_dce_mail_job() -> None:
    """Every 2 minutes (ADR-055): the DCE mailbox, when switched on in the administration."""
    from app.integrations.imap_mailbox import MailboxError, open_mailbox
    from app.services import inbound_mail

    if not inbound_mail.active():
        return
    try:
        box = open_mailbox()
    except MailboxError as exc:
        logging.getLogger("pilao.dce_mail").warning("DCE mailbox not read: %s", exc)
        return
    try:
        result = inbound_mail.poll(
            get_sessionmaker(), box, get_storage(), get_scanner(), get_job_queue()
        )
    finally:
        box.close()
    if result.read or result.stopped:
        logging.getLogger("pilao.dce_mail").info("DCE mailbox: %s", result)


def purge_quote_imports_job() -> None:
    """Every night (ADR-080): the quotes read and never saved, with their files."""
    from app.services import quote_import

    with get_sessionmaker()() as db:  # unscoped: every company
        quote_import.purge(db, get_storage())


def purge_profile_reads_job() -> None:
    """Every night (ADR-101): the sheets and photos read for the profile and never saved."""
    from app.services import profile_reads

    with get_sessionmaker()() as db:  # unscoped: every company
        profile_reads.purge(db, get_storage())


def purge_assistant_files_job() -> None:
    """Every night (ADR-085): the files given to the assistant and left without a place."""
    from app.services.assistant import joined

    with get_sessionmaker()() as db:  # unscoped: every company
        joined.purge(db, get_storage())


def send_reminders_job() -> None:
    """Every five minutes (ADR-087): « rappelle-moi… », to the person who asked."""
    from app.services.assistant import reminders

    with get_sessionmaker()() as db:  # unscoped: every company
        reminders.send_due(db, get_mailer())


def purge_dce_mail_job() -> None:
    """Every night (ADR-055): « À classer » left too long, old traces of e-mails."""
    from app.services import inbound_mail

    with get_sessionmaker()() as db:  # unscoped: every company
        inbound_mail.purge(db, get_storage())
