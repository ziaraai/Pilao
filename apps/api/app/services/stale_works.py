"""Works left for dead (lot 4, final review C2).

A worker killed mid-job (out of memory, a redeploy), a timeout or every RQ retry spent leaves
an analysis, a chapter or a reading « en cours » for ever, with its credits taken. The sweep,
run every 15 minutes by ``app/workers/cron.py``, closes them as failed, which gives their
credits back (``set_job_status(..., "error")``); the workers never run a closed work.
"""

from datetime import UTC, datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db.models import (
    AnalysisComment,
    ConsultationRead,
    DceAnalysis,
    Job,
    MarkerFill,
    MemoirComment,
    MemoirSection,
    PriceSheet,
    ProfileRead,
    Quote,
    QuoteImport,
    SurfaceRead,
)
from app.services import analysis_comments as comments_svc
from app.services import consultation_read as consultation_svc
from app.services import dce_analysis as analysis_svc
from app.services import dce_retrieval as retrieval
from app.services import marker_fill as fills_svc
from app.services import memoir_comments as changes_svc
from app.services import memoir_drafting as drafting
from app.services import pricing as pricing_svc
from app.services import profile_prefill as prefill
from app.services import profile_reads as reads_svc
from app.services import quote_import as imports_svc
from app.services import quotes as quotes_svc
from app.services import surfaces as surfaces_svc
from app.services.assistant import live as live_svc
from app.workers.queue import JobQueue


def sweep_stale_works(db: Session, queue: JobQueue, now: datetime | None = None) -> int:
    """Close every dead work of every company (unscoped session); returns how many."""
    now = now or datetime.now(UTC)
    analyses = db.scalars(
        select(DceAnalysis).where(
            DceAnalysis.status.in_(("pending", "processing")),
            DceAnalysis.updated_at < now - analysis_svc.STALE_AFTER,
        )
    ).all()
    for analysis in analyses:
        analysis_svc.close_stale(db, analysis)
    sections = db.scalars(
        select(MemoirSection).where(
            MemoirSection.status.in_(("pending", "generating")),
            MemoirSection.updated_at < now - drafting.SECTION_STALE_AFTER,
        )
    ).all()
    for section in sections:
        drafting.close_stale_section(db, section)
    readings = db.scalars(
        select(Job).where(
            Job.kind == prefill.JOB_KIND,
            Job.status.in_(("pending", "running")),
            func.coalesce(Job.started_at, Job.created_at) < now - prefill.STALE,
        )
    ).all()
    for job in readings:
        if job.ref_id is None:
            continue
        latest = prefill.latest_job(db, job.ref_id)
        if latest is not None and latest.id == job.id:
            prefill.close_stale(db, job.ref_id)
        else:  # an older one, forgotten under a newer reading: no charge of its own to find
            job.status, job.error, job.finished_at = "error", prefill.INTERRUPTED, now
    fetches = retrieval.close_stale(db, now)  # a DCE retrieval left « en cours »
    fills = db.scalars(  # « Ce qu'il manque »: a completion left « en cours » (ADR-048)
        select(MarkerFill).where(
            MarkerFill.status.in_(("pending", "running")),
            MarkerFill.updated_at < now - fills_svc.STALE_AFTER,
        )
    ).all()
    for fill in fills:
        fills_svc.close_stale(db, fill)
    price_reads = db.scalars(  # chiffrage: a price file reading left « en cours » (ADR-049)
        select(PriceSheet).where(
            PriceSheet.status == "reading",
            PriceSheet.updated_at < now - pricing_svc.STALE_AFTER,
        )
    ).all()
    for sheet in price_reads:
        pricing_svc.close_stale(db, sheet)
    quotes = db.scalars(  # consultations: a quote left « en préparation » (ADR-052)
        select(Quote).where(
            Quote.status == "drafting", Quote.updated_at < now - quotes_svc.STALE_AFTER
        )
    ).all()
    for quote in quotes:
        quotes_svc.close_stale(db, quote)
    consultation_reads = db.scalars(  # a consultation's documents left « en lecture » (25/11)
        select(ConsultationRead).where(
            ConsultationRead.status == "reading",
            ConsultationRead.updated_at < now - consultation_svc.STALE_AFTER,
        )
    ).all()
    for read in consultation_reads:
        consultation_svc.close_stale(db, read)
    surface_reads = db.scalars(  # estimated hours: surfaces left « en lecture » (ADR-062)
        select(SurfaceRead).where(
            SurfaceRead.status == "reading",
            SurfaceRead.updated_at < now - surfaces_svc.STALE_AFTER,
        )
    ).all()
    for surfaces in surface_reads:
        surfaces_svc.close_stale(db, surfaces)
    reviews = db.scalars(  # a commented point left « en relecture » (ADR-068)
        select(AnalysisComment).where(
            AnalysisComment.status == "reading",
            AnalysisComment.updated_at < now - comments_svc.STALE_AFTER,
        )
    ).all()
    for review in reviews:
        comments_svc.close_stale(db, review)
    changes = db.scalars(  # a commented passage left « en correction » (ADR-078)
        select(MemoirComment).where(
            MemoirComment.status == "working",
            MemoirComment.updated_at < now - changes_svc.STALE_AFTER,
        )
    ).all()
    for change in changes:
        changes_svc.close_stale(db, change)
    imports = db.scalars(  # a quote made before left « en lecture » (ADR-080)
        select(QuoteImport).where(
            QuoteImport.status == "reading",
            QuoteImport.updated_at < now - imports_svc.STALE_AFTER,
        )
    ).all()
    for item in imports:
        imports_svc.close_stale(db, item)
    sheets = db.scalars(  # a plate, a sheet or a CV left « en lecture » (ADR-101)
        select(ProfileRead).where(
            ProfileRead.status == "reading",
            ProfileRead.updated_at < now - reads_svc.STALE_AFTER,
        )
    ).all()
    for one in sheets:
        reads_svc.close_stale(db, one)
    db.commit()
    calls = live_svc.close_quiet(db, now)  # a live conversation whose page is gone (ADR-073)
    for memoir_id in {s.memoir_id for s in sections}:
        drafting.maybe_finish(db, memoir_id, queue)  # the memoir may have nothing left to draft
    return (
        len(analyses)
        + len(sections)
        + len(readings)
        + fetches
        + len(fills)
        + len(price_reads)
        + len(quotes)
        + len(consultation_reads)
        + len(surface_reads)
        + len(reviews)
        + len(changes)
        + len(imports)
        + len(sheets)
        + calls
    )
