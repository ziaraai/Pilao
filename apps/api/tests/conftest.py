import os
import uuid
from collections.abc import Callable, Iterator
from typing import Any

os.environ.setdefault("ENVIRONMENT", "test")
os.environ.setdefault("DATABASE_URL", "postgresql+psycopg://pilao:pilao@localhost:5432/pilao_test")

import pytest
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import Connection, Engine, create_engine, select, text
from sqlalchemy.orm import Session

from alembic import command
from app.core.email import Email


def alembic_config(engine: Engine) -> Config:
    cfg = Config("alembic.ini")
    cfg.attributes["engine"] = engine
    return cfg


@pytest.fixture(scope="session")
def engine() -> Iterator[Engine]:
    url = os.environ["DATABASE_URL"]
    # The fixture drops the whole schema: never let it run against a real database.
    assert url.rsplit("/", 1)[-1].endswith("_test"), "tests need a *_test database"
    eng = create_engine(url)
    with eng.begin() as conn:
        conn.execute(text("DROP SCHEMA public CASCADE; CREATE SCHEMA public"))
    command.upgrade(alembic_config(eng), "head")
    yield eng
    eng.dispose()


@pytest.fixture
def conn(engine: Engine) -> Iterator[Connection]:
    """One connection inside an outer transaction that is always rolled back."""
    connection = engine.connect()
    trans = connection.begin()
    yield connection
    trans.rollback()
    connection.close()


@pytest.fixture(autouse=True)
def runtime_reads_the_test_database(request: pytest.FixtureRequest) -> Iterator[None]:
    """Lot 5: the settings in use are read through the test's own connection (its rows are
    never committed); a test without a database sees the server's values only."""
    from app.core import runtime
    from app.db.models import PlatformSetting

    if {"conn", "db", "make_client"} & set(request.fixturenames):
        conn = request.getfixturevalue("conn")

        def load() -> list[PlatformSetting]:
            with _new_session(conn) as session:
                return list(session.scalars(select(PlatformSetting)))

        runtime.set_loader(load)
    else:
        runtime.set_loader(list)
    yield
    runtime.set_loader(None)


@pytest.fixture(autouse=True)
def credits_aplenty(request: pytest.FixtureRequest) -> None:
    """Lot 4: the tests of the paid actions written before the credits do not count them; the
    test modules that check the credits themselves declare ``REAL_CREDITS = True``."""
    if getattr(request.module, "REAL_CREDITS", False):
        return
    if not {"conn", "db", "make_client"} & set(request.fixturenames):
        return
    request.getfixturevalue("conn").execute(text("UPDATE plans SET monthly_credits = 100000"))


def _new_session(conn: Connection) -> Session:
    return Session(conn, join_transaction_mode="create_savepoint", expire_on_commit=False)


@pytest.fixture
def db(conn: Connection) -> Iterator[Session]:
    session = _new_session(conn)
    yield session
    session.close()


class Outbox:
    def __init__(self) -> None:
        self.sent: list[Email] = []

    def send(self, message: Email) -> None:
        self.sent.append(message)

    def last_token(self) -> str:
        return self.sent[-1].body.split("token=")[1].split()[0]


class MemoryStorage:
    """In-memory ObjectStorage for API tests (S3 itself is covered with moto)."""

    def __init__(self) -> None:
        self.objects: dict[str, bytes] = {}
        self.fail_put = False
        self.free: int | None = None

    def put(self, key: str, fileobj, content_type: str) -> None:  # type: ignore[no-untyped-def]
        if self.fail_put:
            raise RuntimeError("storage down")
        from app.storage.objects import _KEY

        assert _KEY.fullmatch(key), f"the server's disk would refuse {key!r}"
        fileobj.seek(0)
        self.objects[key] = fileobj.read()
        fileobj.seek(0)

    def get(self, key: str):  # type: ignore[no-untyped-def]
        import io

        return io.BytesIO(self.objects[key])

    def delete(self, key: str) -> None:
        self.objects.pop(key, None)

    def signed_download_url(self, key: str, filename: str, ttl_seconds: int) -> str:
        return f"https://storage.test/{key}?name={filename}&expires={ttl_seconds}&sig=abc"

    def signed_view_url(self, key: str, filename: str, mime: str, ttl_seconds: int) -> str:
        return f"https://storage.test/{key}?name={filename}&view={mime}&sig=abc"

    def free_bytes(self) -> int | None:
        return self.free


class FakeScanner:
    """Flags any content containing the EICAR marker; can simulate an outage."""

    def __init__(self) -> None:
        self.down = False
        self.too_large = False

    def scan(self, fileobj) -> str | None:  # type: ignore[no-untyped-def]
        from app.storage.antivirus import ScannerUnavailable, ScanTooLarge

        if self.down:
            raise ScannerUnavailable("down")
        if self.too_large:
            raise ScanTooLarge("INSTREAM size limit exceeded")
        fileobj.seek(0)
        found = b"EICAR-STANDARD-ANTIVIRUS-TEST-FILE" in fileobj.read()
        fileobj.seek(0)
        return "Eicar-Test-Signature" if found else None


@pytest.fixture
def storage() -> MemoryStorage:
    return MemoryStorage()


@pytest.fixture
def scanner() -> FakeScanner:
    return FakeScanner()


class CountingEmbedder:
    """HashEmbedder that records every batch and can be told to fail or return bad shapes."""

    def __init__(self) -> None:
        from app.ai.embeddings import HashEmbedder
        from app.core.config import get_settings

        self._inner = HashEmbedder(get_settings().embedding_dim)
        self.batches: list[list[str]] = []
        self.fail_times = 0
        self.bad_dim = False

    @property
    def model(self) -> str:
        return self._inner.model

    @property
    def texts_embedded(self) -> int:
        return sum(len(b) for b in self.batches)

    def embed(self, texts: list[str]):  # type: ignore[no-untyped-def]
        from app.ai.embeddings import EmbeddingError, EmbeddingResult

        if self.fail_times > 0:
            self.fail_times -= 1
            raise EmbeddingError("provider down")
        self.batches.append(list(texts))
        result = self._inner.embed(texts)
        if self.bad_dim:
            return EmbeddingResult([v[:10] for v in result.vectors], "bad", 0, 0.0)
        return result


class FakeQueue:
    """Collects enqueued documents; ``drain`` plays the worker on the test connection."""

    def __init__(
        self,
        conn: Connection,
        storage: MemoryStorage,
        embedder: CountingEmbedder,
        scanner: "FakeScanner",
    ) -> None:
        self._conn, self._storage, self._embedder = conn, storage, embedder
        self._scanner = scanner
        self.outbox: Outbox | None = None
        self.pending: list[uuid.UUID] = []
        self.pending_reads: list[uuid.UUID] = []
        self.pending_dce: list[uuid.UUID] = []
        self.pending_analyses: list[uuid.UUID] = []
        self.pending_preparations: list[uuid.UUID] = []
        self.pending_sections: list[uuid.UUID] = []
        self.pending_conformity: list[uuid.UUID] = []
        self.pending_reviews: list[uuid.UUID] = []
        self.pending_exports: list[uuid.UUID] = []
        self.pending_match: list[list[uuid.UUID]] = []
        self.pending_rematch: list[uuid.UUID] = []
        self.pending_score: list[uuid.UUID] = []
        self.pending_org_exports: list[uuid.UUID] = []
        self.pending_prefill: list[uuid.UUID] = []
        self.pending_fills: list[uuid.UUID] = []
        self.pending_price_reads: list[uuid.UUID] = []
        self.pending_quote_imports: list[uuid.UUID] = []
        self.pending_profile_reads: list[uuid.UUID] = []
        self.pending_consultation_reads: list[uuid.UUID] = []
        self.pending_surface_reads: list[uuid.UUID] = []
        self.pending_reviews: list[uuid.UUID] = []
        self.pending_past_awards: list[tuple[str, uuid.UUID]] = []
        self.pending_changes: list[uuid.UUID] = []
        self.pending_quotes: list[tuple[uuid.UUID, bool]] = []
        self.pending_restyles: list[uuid.UUID] = []
        self.pending_answers: list[tuple[str, uuid.UUID]] = []
        self.pending_request_reads: list[uuid.UUID] = []
        self.pending_requests: list[tuple[str, uuid.UUID]] = []  # (follow or prepare, id)
        self.pending_invoice_files: list[uuid.UUID] = []
        self.pending_order_files: list[uuid.UUID] = []
        self.pending_imports: list[str] = []
        self.pending_fetches: list[tuple[uuid.UUID, int]] = []  # (fetch, delay in seconds)
        self.pending_collects: list[tuple[uuid.UUID, str, int]] = []  # (chain, until, delay)
        self.pending_shares: list[uuid.UUID] = []
        self.delayed_shares: list[tuple[uuid.UUID, int]] = []  # (dossier, delay in seconds)
        self.pending_uploads: list[uuid.UUID] = []
        self.ocr = None  # set to an OCR engine to exercise scanned pages
        self.down = False
        self.outbox: Outbox | None = None  # mails of the DCE updates (set by the fixture)
        self.gate = FreeGate()

    def enqueue_index_document(self, doc_id: uuid.UUID) -> None:
        if self.down:
            raise ConnectionError("redis down")
        self.pending.append(doc_id)

    def enqueue_read_compliance_document(self, doc_id: uuid.UUID) -> None:
        if self.down:
            raise ConnectionError("redis down")
        self.pending_reads.append(doc_id)

    def drain_reads(self, reader) -> None:  # type: ignore[no-untyped-def]
        from app.services.vault import run_read_document

        while self.pending_reads:
            doc_id = self.pending_reads.pop(0)
            with _new_session(self._conn) as session:
                run_read_document(session, doc_id, self._storage, reader)
                self._resume(session, doc_id)

    def enqueue_process_dce(self, version_id: uuid.UUID) -> None:
        if self.down:
            raise ConnectionError("redis down")
        self.pending_dce.append(version_id)

    def drain_dce(self) -> None:
        from app.services.dce import run_process_dce

        while self.pending_dce:
            version_id = self.pending_dce.pop(0)
            with _new_session(self._conn) as session:
                run_process_dce(
                    session,
                    version_id,
                    self._storage,
                    self._scanner,
                    self.ocr,
                    queue=self,
                    mailer=self.outbox,
                )

    def enqueue_fetch_dce(self, fetch_id: uuid.UUID, delay_seconds: int = 0) -> None:
        if self.down:
            raise ConnectionError("redis down")
        self.pending_fetches.append((fetch_id, delay_seconds))

    def enqueue_collect_dce(self, chain_id: uuid.UUID, until: str, delay_seconds: int = 0) -> None:
        if self.down:
            raise ConnectionError("redis down")
        self.pending_collects.append((chain_id, until, delay_seconds))

    def enqueue_share_dce(self, bid_id: uuid.UUID, delay_seconds: int = 0) -> None:
        if self.down:
            raise ConnectionError("redis down")
        if delay_seconds:
            self.delayed_shares.append((bid_id, delay_seconds))
        else:
            self.pending_shares.append(bid_id)

    def enqueue_check_upload(self, upload_id: uuid.UUID, library: bool) -> None:
        if self.down:
            raise ConnectionError("redis down")
        self.pending_uploads.append(upload_id)

    def drain_uploads(self) -> None:
        from app.services.dce_upload import run_check

        while self.pending_uploads:
            upload_id = self.pending_uploads.pop(0)
            with _new_session(self._conn) as session:
                run_check(session, upload_id, self._storage, self._scanner, self)

    def drain_shares(self) -> None:
        from app.services.dce_share import run_share

        while self.pending_shares:
            bid_id = self.pending_shares.pop(0)
            with _new_session(self._conn) as session:
                run_share(session, bid_id, self._storage, self._scanner, self)

    def run_collect(self, robot, references=None) -> None:  # type: ignore[no-untyped-def]
        """One step of the « Tous les DCE » chain: one DCE at most, then queued again.
        ``references``: what BOAMP answers for the notices stored without their reference."""
        from app.services.dce_collect import run_step

        chain_id, until, _ = self.pending_collects.pop(0)
        with _new_session(self._conn) as session:
            run_step(
                session,
                chain_id,
                until,
                robot,
                self._storage,
                self._scanner,
                self,
                self.gate,
                references or (lambda ids: {}),
            )

    def run_fetch(self, fetch_id: uuid.UUID, robot) -> None:  # type: ignore[no-untyped-def]
        from app.services.dce_retrieval import run_fetch

        with _new_session(self._conn) as session:
            run_fetch(session, fetch_id, robot, self._storage, self._scanner, self, self.gate)

    def drain_fetches(self, robot) -> None:  # type: ignore[no-untyped-def]
        """One pass over what is queued now (a postponed fetch is queued again, not rerun)."""
        batch, self.pending_fetches = self.pending_fetches, []
        for fetch_id, _ in batch:
            self.run_fetch(fetch_id, robot)

    def enqueue_analyze_dce(self, analysis_id: uuid.UUID) -> None:
        if self.down:
            raise ConnectionError("redis down")
        self.pending_analyses.append(analysis_id)

    def drain_analyses(self) -> None:
        from app.services.dce_analysis import run_analyze_dce

        while self.pending_analyses:
            analysis_id = self.pending_analyses.pop(0)
            with _new_session(self._conn) as session:
                run_analyze_dce(session, analysis_id)

    def enqueue_prepare_memoir(self, memoir_id: uuid.UUID) -> None:
        if self.down:
            raise ConnectionError("redis down")
        self.pending_preparations.append(memoir_id)

    def drain_preparations(self) -> None:
        """What is settled before the chapters (ADR-108); it queues them."""
        from app.services.memoir_preparation import run_prepare_memoir

        while self.pending_preparations:
            memoir_id = self.pending_preparations.pop(0)
            with _new_session(self._conn) as session:
                run_prepare_memoir(session, memoir_id, self)

    def enqueue_draft_section(self, section_id: uuid.UUID) -> None:
        if self.down:
            raise ConnectionError("redis down")
        self.pending_sections.append(section_id)

    def enqueue_conformity(self, memoir_id: uuid.UUID) -> None:
        if self.down:
            raise ConnectionError("redis down")
        self.pending_conformity.append(memoir_id)

    def enqueue_review_memoir(self, memoir_id: uuid.UUID) -> None:
        if self.down:
            raise ConnectionError("redis down")
        self.pending_reviews.append(memoir_id)

    def drain_memoir(self) -> None:
        """The preparation, every chapter job, then the checks they trigger (as RQ would)."""
        from app.services.memoir_drafting import run_conformity, run_draft_section
        from app.services.memoir_review import run_review_memoir

        self.drain_preparations()
        while self.pending_sections or self.pending_conformity:
            if self.pending_sections:
                section_id = self.pending_sections.pop(0)
                with _new_session(self._conn) as session:
                    run_draft_section(session, section_id, self._embedder, self)
            else:
                memoir_id = self.pending_conformity.pop(0)
                with _new_session(self._conn) as session:
                    run_conformity(session, memoir_id)
        while self.pending_reviews:
            memoir_id = self.pending_reviews.pop(0)
            with _new_session(self._conn) as session:
                run_review_memoir(session, memoir_id)

    def enqueue_export(self, document_id: uuid.UUID) -> None:
        if self.down:
            raise ConnectionError("redis down")
        self.pending_exports.append(document_id)

    def drain_exports(self, converter) -> None:  # type: ignore[no-untyped-def]
        from app.services.exports import run_export

        while self.pending_exports:
            document_id = self.pending_exports.pop(0)
            with _new_session(self._conn) as session:
                run_export(session, document_id, self._storage, converter)

    def enqueue_match_tenders(self, tender_ids: list[uuid.UUID]) -> None:
        if self.down:
            raise ConnectionError("redis down")
        self.pending_match.append(list(tender_ids))

    def enqueue_rematch_org(self, org_id: uuid.UUID) -> None:
        if self.down:
            raise ConnectionError("redis down")
        self.pending_rematch.append(org_id)

    def enqueue_score_tenders(self, org_id: uuid.UUID) -> None:
        if self.down:
            raise ConnectionError("redis down")
        if org_id not in self.pending_score:  # several queued jobs would score nothing more
            self.pending_score.append(org_id)

    def drain_tenders(self) -> None:
        """Matching (unscoped), profile re-matching, then scoring, as the worker would."""
        from app.services.tenders import match_tenders, rematch_org, score_org

        while self.pending_match or self.pending_rematch or self.pending_score:
            if self.pending_match:
                ids = self.pending_match.pop(0)
                with _new_session(self._conn) as session:
                    match_tenders(session, ids, self)
            elif self.pending_rematch:
                org_id = self.pending_rematch.pop(0)
                with _new_session(self._conn) as session:
                    rematch_org(session, org_id, self)
            else:
                org_id = self.pending_score.pop(0)
                with _new_session(self._conn) as session:
                    score_org(session, org_id, self)

    def enqueue_org_export(self, request_id: uuid.UUID) -> None:
        if self.down:
            raise ConnectionError("redis down")
        self.pending_org_exports.append(request_id)

    def drain_org_exports(self) -> None:
        from app.services.org_data import run_org_export

        while self.pending_org_exports:
            request_id = self.pending_org_exports.pop(0)
            with _new_session(self._conn) as session:
                run_org_export(session, request_id, self._storage)

    def enqueue_profile_prefill(self, org_id: uuid.UUID) -> None:
        if self.down:
            raise ConnectionError("redis down")
        self.pending_prefill.append(org_id)

    def enqueue_fill_marker(self, fill_id: uuid.UUID) -> None:
        if self.down:
            raise ConnectionError("redis down")
        self.pending_fills.append(fill_id)

    def enqueue_read_prices(self, sheet_id: uuid.UUID) -> None:
        if self.down:
            raise ConnectionError("redis down")
        self.pending_price_reads.append(sheet_id)

    def enqueue_import_quote(self, import_id: uuid.UUID) -> None:
        if self.down:
            raise ConnectionError("redis down")
        self.pending_quote_imports.append(import_id)

    def enqueue_read_sheet(self, read_id: uuid.UUID) -> None:
        if self.down:
            raise ConnectionError("redis down")
        self.pending_profile_reads.append(read_id)

    def enqueue_draft_quote(self, quote_id: uuid.UUID, summarize: bool) -> None:
        if self.down:
            raise ConnectionError("redis down")
        self.pending_quotes.append((quote_id, summarize))

    def _post(self, session: Session, kind: Any, record_id: uuid.UUID) -> None:
        """As the worker does once a file is made: the e-mail that waited for it leaves."""
        from app.services.crm_post import send_waiting

        if self.outbox is not None:
            send_waiting(session, kind, record_id, self.outbox, self._storage)

    def drain_quotes(self, converter) -> None:  # type: ignore[no-untyped-def]
        from app.services.quotes import run_draft_quote
        from app.services.requests.offers import quote_ready

        while self.pending_quotes:
            quote_id, summarize = self.pending_quotes.pop(0)
            with _new_session(self._conn) as session:
                run_draft_quote(session, quote_id, self._storage, converter, summarize)
                self._post(session, "quote", quote_id)
                quote_ready(session, quote_id, self.outbox)

    def enqueue_restyle_quotes(self, org_id: uuid.UUID) -> None:
        self.pending_restyles.append(org_id)

    def drain_restyles(self, converter) -> None:  # type: ignore[no-untyped-def]
        from app.services.document_settings import restyle_quotes

        while self.pending_restyles:
            org_id = self.pending_restyles.pop(0)
            with _new_session(self._conn) as session:
                restyle_quotes(session, org_id, self._storage, converter)

    def enqueue_read_request(self, request_id: uuid.UUID) -> None:
        if self.down:
            raise ConnectionError("redis down")
        self.pending_request_reads.append(request_id)

    def enqueue_follow_request(self, request_id: uuid.UUID) -> None:
        if self.down:
            raise ConnectionError("redis down")
        self.pending_requests.append(("follow", request_id))

    def enqueue_prepare_offer(self, offer_id: uuid.UUID) -> None:
        if self.down:
            raise ConnectionError("redis down")
        self.pending_requests.append(("prepare", offer_id))

    def drain_requests(self, mailer: Any = None) -> None:
        from app.services.requests import dispatch

        while self.pending_requests:
            kind, record_id = self.pending_requests.pop(0)
            with _new_session(self._conn) as session:
                if kind == "follow":
                    dispatch.follow(session, record_id, mailer or self.outbox, self)
                else:
                    dispatch.prepare(session, record_id, mailer or self.outbox)

    def drain_request_reads(self) -> None:
        from app.services.requests.reading import run_read_request

        while self.pending_request_reads:
            request_id = self.pending_request_reads.pop(0)
            with _new_session(self._conn) as session:
                run_read_request(session, request_id, self._storage)

    def enqueue_quote_answer(self, link_id: uuid.UUID) -> None:
        if self.down:
            raise ConnectionError("redis down")
        self.pending_answers.append(("answer", link_id))

    def enqueue_quote_question(self, question_id: uuid.UUID) -> None:
        if self.down:
            raise ConnectionError("redis down")
        self.pending_answers.append(("question", question_id))

    def drain_answers(self, mailer: Any = None) -> None:
        from app.services import quote_answers

        while self.pending_answers:
            kind, record_id = self.pending_answers.pop(0)
            with _new_session(self._conn) as session:
                if kind == "answer":
                    quote_answers.tell_answer(
                        session, record_id, mailer or self.outbox, self._storage
                    )
                else:
                    quote_answers.tell_question(session, record_id, mailer or self.outbox)

    def enqueue_invoice_file(self, invoice_id: uuid.UUID) -> None:
        if self.down:
            raise ConnectionError("redis down")
        self.pending_invoice_files.append(invoice_id)

    def drain_invoice_files(self, converter) -> None:  # type: ignore[no-untyped-def]
        from app.services.crm_invoice_files import run_invoice_file

        while self.pending_invoice_files:
            invoice_id = self.pending_invoice_files.pop(0)
            with _new_session(self._conn) as session:
                run_invoice_file(session, invoice_id, self._storage, converter)
                self._post(session, "invoice", invoice_id)

    def enqueue_order_file(self, order_id: uuid.UUID) -> None:
        if self.down:
            raise ConnectionError("redis down")
        self.pending_order_files.append(order_id)

    def drain_order_files(self, converter) -> None:  # type: ignore[no-untyped-def]
        from app.services.crm_order_files import run_order_file

        while self.pending_order_files:
            order_id = self.pending_order_files.pop(0)
            with _new_session(self._conn) as session:
                run_order_file(session, order_id, self._storage, converter)
                self._post(session, "order", order_id)

    def enqueue_read_consultation(self, read_id: uuid.UUID) -> None:
        if self.down:
            raise ConnectionError("redis down")
        self.pending_consultation_reads.append(read_id)

    def drain_consultation_reads(self) -> None:
        from app.services.consultation_read import run_read_consultation

        while self.pending_consultation_reads:
            read_id = self.pending_consultation_reads.pop(0)
            with _new_session(self._conn) as session:
                run_read_consultation(session, read_id, self)

    def _resume(self, session: Session, work: uuid.UUID) -> None:
        """Given or asked to the assistant: its tool goes on, like in the worker."""
        from app.services.assistant.asker import Means
        from app.services.assistant.talk import resume

        mailer = self.outbox or Outbox()
        means = Means(self, mailer, self._storage, NoDirectory(), self._embedder)  # type: ignore[arg-type]
        resume(session, work, means)

    def drain_quote_imports(self) -> None:
        from app.services.quote_import import run_import_quote

        while self.pending_quote_imports:
            import_id = self.pending_quote_imports.pop(0)
            with _new_session(self._conn) as session:
                run_import_quote(session, import_id, self._storage)
                self._resume(session, import_id)

    def drain_profile_reads(self) -> None:
        from app.services.profile_reads import run_read_sheet

        while self.pending_profile_reads:
            read_id = self.pending_profile_reads.pop(0)
            with _new_session(self._conn) as session:
                run_read_sheet(session, read_id, self._storage)
                self._resume(session, read_id)

    def drain_price_reads(self) -> None:
        from app.services.pricing import run_read_prices

        while self.pending_price_reads:
            sheet_id = self.pending_price_reads.pop(0)
            with _new_session(self._conn) as session:
                run_read_prices(session, sheet_id, self._storage)
                self._resume(session, sheet_id)

    def enqueue_past_awards(self, kind: str, ref_id: uuid.UUID) -> None:
        if self.down:
            raise ConnectionError("redis down")
        self.pending_past_awards.append((kind, ref_id))

    def drain_past_awards(self) -> None:
        from app.services.past_award_searches import run

        while self.pending_past_awards:
            kind, ref_id = self.pending_past_awards.pop(0)
            with _new_session(self._conn) as session:
                run(session, kind, ref_id)  # type: ignore[arg-type]

    def enqueue_review_point(self, comment_id: uuid.UUID) -> None:
        if self.down:
            raise ConnectionError("redis down")
        self.pending_reviews.append(comment_id)

    def drain_reviews(self) -> None:
        from app.services.analysis_comments import run_review_point

        while self.pending_reviews:
            comment_id = self.pending_reviews.pop(0)
            with _new_session(self._conn) as session:
                run_review_point(session, comment_id)

    def enqueue_change_passage(self, comment_id: uuid.UUID) -> None:
        if self.down:
            raise ConnectionError("redis down")
        self.pending_changes.append(comment_id)

    def drain_changes(self) -> None:
        from app.services.memoir_comments import run_change_passage

        while self.pending_changes:
            comment_id = self.pending_changes.pop(0)
            with _new_session(self._conn) as session:
                run_change_passage(session, comment_id)

    def enqueue_read_surfaces(self, read_id: uuid.UUID) -> None:
        if self.down:
            raise ConnectionError("redis down")
        self.pending_surface_reads.append(read_id)

    def drain_surface_reads(self) -> None:
        from app.services.surfaces import run_read_surfaces

        while self.pending_surface_reads:
            read_id = self.pending_surface_reads.pop(0)
            with _new_session(self._conn) as session:
                run_read_surfaces(session, read_id)
                self._resume(session, read_id)

    def drain_fills(self) -> None:
        from app.services.marker_fill import run_fill_marker

        while self.pending_fills:
            fill_id = self.pending_fills.pop(0)
            with _new_session(self._conn) as session:
                run_fill_marker(session, fill_id)

    def enqueue_import_source(self, source: str) -> None:
        if self.down:
            raise ConnectionError("redis down")
        self.pending_imports.append(source)

    def drain_profile_prefill(self) -> None:
        from app.services.profile_prefill import run_profile_prefill

        while self.pending_prefill:
            org_id = self.pending_prefill.pop(0)
            with _new_session(self._conn) as session:
                run_profile_prefill(session, org_id, self._storage)

    def drain(self) -> None:
        from app.services.knowledge import run_index_document

        while self.pending:
            doc_id = self.pending.pop(0)
            with _new_session(self._conn) as session:
                run_index_document(session, doc_id, self._storage, self._embedder)


@pytest.fixture
def embedder() -> CountingEmbedder:
    return CountingEmbedder()


@pytest.fixture
def queue(
    conn: Connection,
    storage: MemoryStorage,
    embedder: CountingEmbedder,
    scanner: FakeScanner,
    outbox: Outbox,
) -> FakeQueue:
    fake = FakeQueue(conn, storage, embedder, scanner)
    fake.outbox = outbox
    return fake


class FreeGate:
    """The per-site lock of the DCE robot, always free (``free=False``: the site is busy)."""

    def __init__(self) -> None:
        self.free = True
        self.calls: list[tuple[str, str]] = []

    def acquire(self, host: str) -> bool:
        self.calls.append(("acquire", host))
        return self.free

    def release(self, host: str) -> None:
        self.calls.append(("release", host))

    def wait_gap(self, host: str) -> None:
        self.calls.append(("wait_gap", host))


class FakeRobot:
    """The DCE robot without a browser: ``result`` is the ZIP's bytes or the error to raise;
    ``facts`` what ``inspect`` reads (or the error to raise); ``found`` the consultation
    ``find`` gives (or the error to raise); ``on_fetch`` runs mid-fetch."""

    def __init__(
        self,
        result: "bytes | Exception | None" = None,
        facts: "Any" = None,
        filename: str = "DCE.zip",
        on_fetch: "Callable[[], None] | None" = None,
        found: "str | Exception" = "4242",
    ) -> None:
        from datetime import UTC, datetime

        from app.domain.dce_sources import PageFacts
        from tests.fixtures.fake_atexo import dce_zip

        self.result = dce_zip() if result is None else result
        deadline = datetime(2026, 11, 30, 11, 0, tzinfo=UTC)
        self.facts = facts if facts is not None else PageFacts("0,01 Mo", deadline, False)
        self.filename = filename
        self.on_fetch = on_fetch
        self.found = found
        self.calls: list[tuple[str, Any]] = []
        self.written: list[Any] = []

    def inspect(self, src: Any) -> Any:
        self.calls.append(("inspect", src.url))
        if isinstance(self.facts, Exception):
            raise self.facts
        return self.facts

    def find(self, src: Any, reference: str, title: str) -> Any:
        from app.domain.dce_sources import recognize

        self.calls.append(("find", (src.host, reference, title)))
        if isinstance(self.found, Exception):
            raise self.found
        return recognize(
            f"{src.scheme}://{src.host}/entreprise/consultation/{self.found}?orgAcronyme=a1b"
        )

    def fetch(self, src: Any, identity: Any, dest: Any, max_bytes: int) -> Any:
        from app.integrations.atexo import Fetched

        self.calls.append(("fetch", identity))
        if isinstance(self.result, Exception):
            raise self.result
        path = dest / self.filename
        path.write_bytes(self.result)
        self.written.append(path)
        if self.on_fetch is not None:
            self.on_fetch()
        facts = self.facts if not isinstance(self.facts, Exception) else None
        return Fetched(
            path,
            self.filename,
            facts.size_label if facts else None,
            facts.deadline_at if facts else None,
        )


class FakeReader:
    """Stands in for the vision model: returns ``result`` or raises ``error``."""

    def __init__(self) -> None:
        self.result = None
        self.error: Exception | None = None
        self.calls = 0

    def read(self, db, org, fileobj, mime):  # type: ignore[no-untyped-def]
        self.calls += 1
        if self.error is not None:
            raise self.error
        return self.result


@pytest.fixture
def reader() -> FakeReader:
    return FakeReader()


class NoDirectory:
    """Default registry stub: knows no company."""

    def lookup_siret(self, siret: str) -> None:
        return None


@pytest.fixture
def outbox() -> Outbox:
    return Outbox()


class FakeOpenRouter:
    """OpenRouter for the tests (lot 5): a small catalogue; keys starting with
    ``sk-or-v1-good`` are accepted; ``down`` makes every call fail."""

    def __init__(self) -> None:
        from app.ai.openrouter import CatalogueModel, Credit

        def model(model_id: str, name: str, images: bool = False) -> CatalogueModel:
            return CatalogueModel(model_id, name, 0.0000001, 0.0000005, 128000, True, images)

        self.catalogue = [
            model("acme/small", "Acme Small"),
            model("acme/vision", "Acme Vision", images=True),
            model("acme/small:free", "Acme Small (free)"),
            model("~acme/latest", "Acme Latest"),
        ]
        self.credit_value = Credit(5.0, 1.32)
        self.down = False
        self.model_reads = 0
        self.listening: list[str] = []
        self.speaking: list[Any] = []

    def _check(self) -> None:
        from app.ai.openrouter import OpenRouterUnavailable

        if self.down:
            raise OpenRouterUnavailable("OpenRouter injoignable (test)")

    def models(self, timeout: float | None = None) -> list[Any]:
        self._check()
        self.model_reads += 1
        return list(self.catalogue)

    def listening_models(self) -> list[str]:
        self._check()
        return self.listening

    def speaking_models(self) -> list[Any]:
        self._check()
        return self.speaking

    def check_key(self, key: str) -> None:
        from app.ai.openrouter import KeyRefused

        self._check()
        if not key.startswith("sk-or-v1-good"):
            raise KeyRefused("Clé refusée par OpenRouter.")

    def credit(self, key: str) -> Any:
        self._check()
        return self.credit_value


@pytest.fixture
def openrouter() -> FakeOpenRouter:
    from app.services.admin import settings as settings_svc

    settings_svc.clear_catalogue_cache()
    return FakeOpenRouter()


@pytest.fixture
def make_client(
    conn: Connection,
    outbox: Outbox,
    storage: MemoryStorage,
    scanner: FakeScanner,
    queue: FakeQueue,
    embedder: CountingEmbedder,
    openrouter: FakeOpenRouter,
) -> Iterator[Callable[[], TestClient]]:
    """Factory of independent HTTP clients (own cookie jar), one DB session per request."""
    from app.ai.embeddings import get_embedder
    from app.ai.openrouter import get_openrouter
    from app.core.email import get_mailer
    from app.db.session import get_db
    from app.integrations.recherche_entreprises import get_company_directory
    from app.main import app
    from app.routers.files import _scanner
    from app.storage.objects import get_storage
    from app.workers.queue import get_job_queue

    def override_db() -> Iterator[Session]:
        with _new_session(conn) as session:
            yield session

    app.dependency_overrides[get_db] = override_db
    app.dependency_overrides[get_mailer] = lambda: outbox
    app.dependency_overrides[get_company_directory] = lambda: NoDirectory()  # never hit the network
    app.dependency_overrides[get_storage] = lambda: storage
    app.dependency_overrides[_scanner] = lambda: scanner
    app.dependency_overrides[get_job_queue] = lambda: queue
    app.dependency_overrides[get_embedder] = lambda: embedder
    app.dependency_overrides[get_openrouter] = lambda: openrouter  # never hit the network
    yield lambda: TestClient(app, headers={"Origin": "http://localhost:3000"})
    app.dependency_overrides.clear()
