"""Background job queue (RQ on Redis). API code only sees the ``JobQueue`` interface."""

import uuid
from datetime import timedelta
from functools import lru_cache
from typing import Any, Protocol

from redis import Redis
from rq import Queue, Retry, get_current_job

from app.core.config import get_settings

# 1 Go of pieces scanned one by one; 300-page DCE with OCR (US-3.2 CA8 targets 5 min for analysis)
DCE_JOB_TIMEOUT_SECONDS = 3600
ANALYSIS_JOB_TIMEOUT_SECONDS = 1800
DRAFT_JOB_TIMEOUT_SECONDS = 900
INDEX_JOB_TIMEOUT_SECONDS = 900
TENDER_JOB_TIMEOUT_SECONDS = 1800
PREFILL_JOB_TIMEOUT_SECONDS = 900
# Minutes of antivirus for a DCE with its plans (ADR-065): its own worker takes these two queues,
# in this order, so that the analyses and the drafts never wait behind them.
DCE_QUEUE = "dce"  # a company's
LIBRARY_QUEUE = "dce-library"  # the administration's, « Tous les DCE »
# What Pilao does by itself, for minutes or an hour (the notices, their scores, the robot's
# evening): its own worker, so that what people ask for never waits behind it (ADR-089).
BACKGROUND_QUEUE = "background"

UPLOAD_JOB_TIMEOUT_SECONDS = 3600  # a DCE of up to 1 Go put together and scanned (ADR-065)
SHARE_JOB_TIMEOUT_SECONDS = 1800  # a DCE of up to 1 Go copied into a dossier (ADR-064)
FETCH_JOB_TIMEOUT_SECONDS = 1800  # the DCE robot: a few pages and a ZIP of up to 1 Go


class JobQueue(Protocol):
    def enqueue_index_document(self, doc_id: uuid.UUID) -> None: ...
    def enqueue_read_compliance_document(self, doc_id: uuid.UUID) -> None: ...
    def enqueue_process_dce(self, version_id: uuid.UUID) -> None: ...
    def enqueue_analyze_dce(self, analysis_id: uuid.UUID) -> None: ...
    def enqueue_prepare_memoir(self, memoir_id: uuid.UUID) -> None: ...
    def enqueue_draft_section(self, section_id: uuid.UUID) -> None: ...
    def enqueue_conformity(self, memoir_id: uuid.UUID) -> None: ...
    def enqueue_review_memoir(self, memoir_id: uuid.UUID) -> None: ...
    def enqueue_export(self, document_id: uuid.UUID) -> None: ...
    def enqueue_match_tenders(self, tender_ids: list[uuid.UUID]) -> None: ...
    def enqueue_rematch_org(self, org_id: uuid.UUID) -> None: ...
    def enqueue_score_tenders(self, org_id: uuid.UUID) -> None: ...
    def enqueue_org_export(self, request_id: uuid.UUID) -> None: ...
    def enqueue_profile_prefill(self, org_id: uuid.UUID) -> None: ...
    def enqueue_import_source(self, source: str) -> None: ...
    def enqueue_fetch_dce(self, fetch_id: uuid.UUID, delay_seconds: int = 0) -> None: ...
    def enqueue_collect_dce(
        self, chain_id: uuid.UUID, until: str, delay_seconds: int = 0
    ) -> None: ...
    def enqueue_share_dce(self, bid_id: uuid.UUID, delay_seconds: int = 0) -> None: ...
    def enqueue_check_upload(self, upload_id: uuid.UUID, library: bool) -> None: ...
    def enqueue_fill_marker(self, fill_id: uuid.UUID) -> None: ...
    def enqueue_read_prices(self, sheet_id: uuid.UUID) -> None: ...
    def enqueue_import_quote(self, import_id: uuid.UUID) -> None: ...
    def enqueue_read_sheet(self, read_id: uuid.UUID) -> None: ...
    def enqueue_read_consultation(self, read_id: uuid.UUID) -> None: ...
    def enqueue_review_point(self, comment_id: uuid.UUID) -> None: ...

    def enqueue_change_passage(self, comment_id: uuid.UUID) -> None: ...
    def enqueue_read_surfaces(self, read_id: uuid.UUID) -> None: ...
    def enqueue_draft_quote(self, quote_id: uuid.UUID, summarize: bool) -> None: ...
    def enqueue_invoice_file(self, invoice_id: uuid.UUID) -> None: ...
    def enqueue_order_file(self, order_id: uuid.UUID) -> None: ...
    def enqueue_restyle_quotes(self, org_id: uuid.UUID) -> None: ...
    def enqueue_quote_answer(self, link_id: uuid.UUID) -> None: ...
    def enqueue_quote_question(self, question_id: uuid.UUID) -> None: ...
    def enqueue_read_request(self, request_id: uuid.UUID) -> None: ...
    def enqueue_follow_request(self, request_id: uuid.UUID) -> None: ...
    def enqueue_prepare_offer(self, offer_id: uuid.UUID) -> None: ...
    def enqueue_past_awards(self, kind: str, ref_id: uuid.UUID) -> None: ...


class RqJobQueue:
    def __init__(self, queue: Queue) -> None:
        self._q = queue

    def _apart(self, name: str) -> Queue:
        return Queue(name, connection=self._q.connection)

    @property
    def _background(self) -> Queue:
        return self._apart(BACKGROUND_QUEUE)

    def enqueue_index_document(self, doc_id: uuid.UUID) -> None:
        self._q.enqueue(
            "app.workers.jobs.index_document_job",
            str(doc_id),
            job_timeout=INDEX_JOB_TIMEOUT_SECONDS,
            result_ttl=3600,
            failure_ttl=7 * 24 * 3600,
            retry=Retry(max=2, interval=[30, 120]),
        )

    def enqueue_read_compliance_document(self, doc_id: uuid.UUID) -> None:
        self._q.enqueue(
            "app.workers.jobs.read_compliance_document_job",
            str(doc_id),
            job_timeout=300,
            result_ttl=3600,
            failure_ttl=7 * 24 * 3600,
            retry=Retry(max=2, interval=[30, 120]),
        )

    def enqueue_process_dce(self, version_id: uuid.UUID) -> None:
        self._q.enqueue(
            "app.workers.jobs.process_dce_job",
            str(version_id),
            job_timeout=DCE_JOB_TIMEOUT_SECONDS,
            result_ttl=3600,
            failure_ttl=7 * 24 * 3600,
            retry=Retry(max=2, interval=[30, 120]),
        )

    def enqueue_analyze_dce(self, analysis_id: uuid.UUID) -> None:
        self._q.enqueue(
            "app.workers.jobs.analyze_dce_job",
            str(analysis_id),
            job_timeout=ANALYSIS_JOB_TIMEOUT_SECONDS,
            result_ttl=3600,
            failure_ttl=7 * 24 * 3600,
            retry=Retry(max=2, interval=[60, 300]),
        )

    def enqueue_prepare_memoir(self, memoir_id: uuid.UUID) -> None:
        # The chapters wait for it: one retry only, soon, then they are written without it.
        self._q.enqueue(
            "app.workers.jobs.prepare_memoir_job",
            str(memoir_id),
            job_timeout=DRAFT_JOB_TIMEOUT_SECONDS,
            result_ttl=3600,
            failure_ttl=7 * 24 * 3600,
            retry=Retry(max=1, interval=[30]),
        )

    def enqueue_draft_section(self, section_id: uuid.UUID) -> None:
        # One job per chapter: several workers draft a memoir in parallel (US-4.2 CA1).
        self._q.enqueue(
            "app.workers.jobs.draft_section_job",
            str(section_id),
            job_timeout=DRAFT_JOB_TIMEOUT_SECONDS,
            result_ttl=3600,
            failure_ttl=7 * 24 * 3600,
            retry=Retry(max=2, interval=[60, 300]),
        )

    def enqueue_conformity(self, memoir_id: uuid.UUID) -> None:
        self._q.enqueue(
            "app.workers.jobs.conformity_job",
            str(memoir_id),
            job_timeout=DRAFT_JOB_TIMEOUT_SECONDS,
            result_ttl=3600,
            failure_ttl=7 * 24 * 3600,
            retry=Retry(max=2, interval=[60, 300]),
        )

    def enqueue_review_memoir(self, memoir_id: uuid.UUID) -> None:
        self._q.enqueue(
            "app.workers.jobs.review_memoir_job",
            str(memoir_id),
            job_timeout=DRAFT_JOB_TIMEOUT_SECONDS,
            result_ttl=3600,
            failure_ttl=7 * 24 * 3600,
            retry=Retry(max=1, interval=[60]),
        )

    def enqueue_export(self, document_id: uuid.UUID) -> None:
        self._q.enqueue(
            "app.workers.jobs.export_job",
            str(document_id),
            job_timeout=DRAFT_JOB_TIMEOUT_SECONDS,
            result_ttl=3600,
            failure_ttl=7 * 24 * 3600,
            retry=Retry(max=2, interval=[30, 120]),
        )

    def enqueue_match_tenders(self, tender_ids: list[uuid.UUID]) -> None:
        self._background.enqueue(
            "app.workers.jobs.match_tenders_job",
            [str(i) for i in tender_ids],
            job_timeout=TENDER_JOB_TIMEOUT_SECONDS,
            result_ttl=3600,
            failure_ttl=7 * 24 * 3600,
            retry=Retry(max=2, interval=[60, 300]),
        )

    def enqueue_rematch_org(self, org_id: uuid.UUID) -> None:
        self._background.enqueue(
            "app.workers.jobs.rematch_org_job",
            str(org_id),
            job_timeout=TENDER_JOB_TIMEOUT_SECONDS,
            result_ttl=3600,
            failure_ttl=7 * 24 * 3600,
            retry=Retry(max=2, interval=[60, 300]),
        )

    def enqueue_score_tenders(self, org_id: uuid.UUID) -> None:
        # Jobs of one company may overlap: each match is claimed before it is scored.
        self._background.enqueue(
            "app.workers.jobs.score_tenders_job",
            str(org_id),
            job_timeout=TENDER_JOB_TIMEOUT_SECONDS,
            result_ttl=0,
            failure_ttl=7 * 24 * 3600,
            retry=Retry(max=2, interval=[60, 300]),
        )

    def enqueue_org_export(self, request_id: uuid.UUID) -> None:
        self._q.enqueue(
            "app.workers.jobs.org_export_job",
            str(request_id),
            job_timeout=TENDER_JOB_TIMEOUT_SECONDS,
            result_ttl=3600,
            failure_ttl=7 * 24 * 3600,
            retry=Retry(max=2, interval=[60, 300]),
        )

    def enqueue_fill_marker(self, fill_id: uuid.UUID) -> None:
        # « Ce qu'il manque » (ADR-048): one short model call per sentence holding the item.
        self._q.enqueue(
            "app.workers.jobs.fill_marker_job",
            str(fill_id),
            job_timeout=600,
            result_ttl=3600,
            failure_ttl=7 * 24 * 3600,
        )

    def enqueue_read_prices(self, sheet_id: uuid.UUID) -> None:
        # Chiffrage (ADR-049): one model call reading the price file's grid.
        self._q.enqueue(
            "app.workers.jobs.read_prices_job",
            str(sheet_id),
            job_timeout=600,
            result_ttl=3600,
            failure_ttl=7 * 24 * 3600,
        )

    def enqueue_import_quote(self, import_id: uuid.UUID) -> None:
        # A quote made before Pilao (ADR-080): one model call reading the file deposited.
        self._q.enqueue(
            "app.workers.jobs.import_quote_job",
            str(import_id),
            job_timeout=600,
            result_ttl=3600,
            failure_ttl=7 * 24 * 3600,
        )

    def enqueue_read_sheet(self, read_id: uuid.UUID) -> None:
        # A plate, a sheet or a CV for the profile (ADR-101): one model call.
        self._q.enqueue(
            "app.workers.jobs.read_sheet_job",
            str(read_id),
            job_timeout=600,
            result_ttl=3600,
            failure_ttl=7 * 24 * 3600,
        )

    def enqueue_read_request(self, request_id: uuid.UUID) -> None:
        # A client waits before the page (ADR-095): one model call.
        self._q.enqueue(
            "app.workers.jobs.read_request_job",
            str(request_id),
            job_timeout=300,
            result_ttl=3600,
            failure_ttl=7 * 24 * 3600,
        )

    def enqueue_follow_request(self, request_id: uuid.UUID) -> None:
        # Its next companies invited, or everyone told that it is over
        self._q.enqueue(
            "app.workers.jobs.follow_request_job",
            str(request_id),
            job_timeout=300,
            result_ttl=3600,
            failure_ttl=7 * 24 * 3600,
        )

    def enqueue_prepare_offer(self, offer_id: uuid.UUID) -> None:
        # One company's quote for a request, then its e-mail: one model call
        self._q.enqueue(
            "app.workers.jobs.prepare_offer_job",
            str(offer_id),
            job_timeout=300,
            result_ttl=3600,
            failure_ttl=7 * 24 * 3600,
        )

    def enqueue_read_consultation(self, read_id: uuid.UUID) -> None:
        # A consultation read from its documents (25/11): one model call, then maybe the
        # reading of its price file.
        self._q.enqueue(
            "app.workers.jobs.read_consultation_job",
            str(read_id),
            job_timeout=600,
            result_ttl=3600,
            failure_ttl=7 * 24 * 3600,
        )

    def enqueue_past_awards(self, kind: str, ref_id: uuid.UUID) -> None:
        # « Qui a gagné avant » (ADR-096): two public lists, a few seconds, someone waits.
        self._q.enqueue(
            "app.workers.jobs.past_awards_job",
            kind,
            str(ref_id),
            job_timeout=240,
            result_ttl=3600,
            failure_ttl=7 * 24 * 3600,
        )

    def enqueue_review_point(self, comment_id: uuid.UUID) -> None:
        # A comment on the analysis (ADR-068): one model call reading one point again.
        self._q.enqueue(
            "app.workers.jobs.review_point_job",
            str(comment_id),
            job_timeout=600,
            result_ttl=3600,
            failure_ttl=7 * 24 * 3600,
        )

    def enqueue_change_passage(self, comment_id: uuid.UUID) -> None:
        # A comment on the memoir (ADR-078): one model call changing one passage.
        self._q.enqueue(
            "app.workers.jobs.change_passage_job",
            str(comment_id),
            job_timeout=600,
            result_ttl=3600,
            failure_ttl=7 * 24 * 3600,
        )

    def enqueue_read_surfaces(self, read_id: uuid.UUID) -> None:
        # Estimated hours (ADR-062): one model call reading the surfaces of the DCE.
        self._q.enqueue(
            "app.workers.jobs.read_surfaces_job",
            str(read_id),
            job_timeout=600,
            result_ttl=3600,
            failure_ttl=7 * 24 * 3600,
        )

    def enqueue_invoice_file(self, invoice_id: uuid.UUID) -> None:
        # CRM invoices (ADR-060): the Word, the PDF/A-3 and its Factur-X XML, no AI.
        self._q.enqueue(
            "app.workers.jobs.invoice_file_job",
            str(invoice_id),
            job_timeout=300,
            result_ttl=3600,
            failure_ttl=7 * 24 * 3600,
        )

    def enqueue_order_file(self, order_id: uuid.UUID) -> None:
        # CRM orders (ADR-061): the bon de commande in Word and PDF, no AI.
        self._q.enqueue(
            "app.workers.jobs.order_file_job",
            str(order_id),
            job_timeout=300,
            result_ttl=3600,
            failure_ttl=7 * 24 * 3600,
        )

    def enqueue_restyle_quotes(self, org_id: uuid.UUID) -> None:
        # another template (ADR-090): the drafts' files made again, behind everything else
        self._background.enqueue(
            "app.workers.jobs.restyle_quotes_job",
            str(org_id),
            job_timeout=3600,
            result_ttl=3600,
            failure_ttl=7 * 24 * 3600,
        )

    def enqueue_quote_answer(self, link_id: uuid.UUID) -> None:
        # a client answered a quote from its link (ADR-093): the signed copy, then the e-mails
        self._q.enqueue(
            "app.workers.jobs.quote_answer_job",
            str(link_id),
            job_timeout=300,
            result_ttl=3600,
            failure_ttl=7 * 24 * 3600,
        )

    def enqueue_quote_question(self, question_id: uuid.UUID) -> None:
        self._q.enqueue(
            "app.workers.jobs.quote_question_job",
            str(question_id),
            job_timeout=300,
            result_ttl=3600,
            failure_ttl=7 * 24 * 3600,
        )

    def enqueue_draft_quote(self, quote_id: uuid.UUID, summarize: bool) -> None:
        # Consultations (ADR-052): at most one model call, then Word, PDF and the bundle.
        self._q.enqueue(
            "app.workers.jobs.draft_quote_job",
            str(quote_id),
            summarize,
            job_timeout=600,
            result_ttl=3600,
            failure_ttl=7 * 24 * 3600,
        )

    def enqueue_profile_prefill(self, org_id: uuid.UUID) -> None:
        # One model call per document of the knowledge base (US-1.6).
        self._q.enqueue(
            "app.workers.jobs.profile_prefill_job",
            str(org_id),
            job_timeout=PREFILL_JOB_TIMEOUT_SECONDS,
            result_ttl=3600,
            failure_ttl=7 * 24 * 3600,
            retry=Retry(max=1, interval=[120]),
        )

    def enqueue_import_source(self, source: str) -> None:
        # « Importer maintenant » from the administration (lot 5): one source, now
        self._background.enqueue(
            "app.workers.jobs.import_source_job",
            source,
            job_timeout=TENDER_JOB_TIMEOUT_SECONDS,
            result_ttl=3600,
            failure_ttl=7 * 24 * 3600,
        )

    def enqueue_collect_dce(self, chain_id: uuid.UUID, until: str, delay_seconds: int = 0) -> None:
        # « Tous les DCE » (ADR-063): one DCE per job, then the chain queues itself again
        options: dict[str, Any] = {
            "job_timeout": FETCH_JOB_TIMEOUT_SECONDS,
            "result_ttl": 3600,
            "failure_ttl": 7 * 24 * 3600,
        }
        job = "app.workers.jobs.collect_dce_job"
        if delay_seconds:
            self._background.enqueue_in(
                timedelta(seconds=delay_seconds), job, str(chain_id), until, **options
            )
        else:
            self._background.enqueue(job, str(chain_id), until, **options)

    def enqueue_check_upload(self, upload_id: uuid.UUID, library: bool) -> None:
        # a DCE sent in small parts: put together, scanned, kept (ADR-065)
        self._apart(LIBRARY_QUEUE if library else DCE_QUEUE).enqueue(
            "app.workers.jobs.check_upload_job",
            str(upload_id),
            job_timeout=UPLOAD_JOB_TIMEOUT_SECONDS,
            result_ttl=3600,
            failure_ttl=7 * 24 * 3600,
            retry=Retry(max=2, interval=[60, 300]),
        )

    def enqueue_share_dce(self, bid_id: uuid.UUID, delay_seconds: int = 0) -> None:
        # a DCE of « Tous les DCE » into a dossier (ADR-064); later when its own is being read
        options: dict[str, Any] = {
            "job_timeout": SHARE_JOB_TIMEOUT_SECONDS,
            "result_ttl": 3600,
            "failure_ttl": 7 * 24 * 3600,
            "retry": Retry(max=2, interval=[60, 300]),
        }
        queue, job = self._apart(DCE_QUEUE), "app.workers.jobs.share_dce_job"
        if delay_seconds > 0:
            queue.enqueue_in(timedelta(seconds=delay_seconds), job, str(bid_id), **options)
        else:
            queue.enqueue(job, str(bid_id), **options)

    def enqueue_fetch_dce(self, fetch_id: uuid.UUID, delay_seconds: int = 0) -> None:
        # The DCE robot (spec « Récupération des DCE »): later when its site is busy
        options: dict[str, Any] = {
            "job_timeout": FETCH_JOB_TIMEOUT_SECONDS,
            "result_ttl": 3600,
            "failure_ttl": 7 * 24 * 3600,
            "retry": Retry(max=2, interval=[60, 300]),
        }
        if delay_seconds > 0:
            self._q.enqueue_in(
                timedelta(seconds=delay_seconds),
                "app.workers.jobs.fetch_dce_job",
                str(fetch_id),
                **options,
            )
        else:
            self._q.enqueue("app.workers.jobs.fetch_dce_job", str(fetch_id), **options)


@lru_cache
def get_job_queue() -> JobQueue:
    return RqJobQueue(Queue("default", connection=Redis.from_url(get_settings().redis_url)))


def will_retry() -> bool:
    """Inside an RQ job: whether RQ runs it again if this attempt fails (``Retry`` left).
    Outside RQ (tests, commands), never."""
    job = get_current_job()
    return bool(job is not None and job.retries_left)
