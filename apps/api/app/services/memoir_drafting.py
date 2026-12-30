"""Chapter drafting (US-4.2, P2-03) and conformity matrix (US-4.3, P2-04)."""

import json
import logging
import re
import uuid
from collections.abc import Sequence
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ai import llm
from app.ai.embeddings import Embedder, EmbeddingError
from app.ai.prompts import load_prompt
from app.core.errors import ApiError
from app.core.tenancy import scope_session
from app.db.models import (
    AuditLog,
    Bid,
    ConformityItem,
    DceAnalysis,
    DceFile,
    DcePage,
    Job,
    Memoir,
    MemoirSection,
    Organization,
    Requirement,
    User,
)
from app.domain import framework_amounts
from app.domain.market_calendar import Dated, calendar, with_calendar
from app.domain.memoir_checks import check_chapter, flag_dicts, force_title, marker_key
from app.domain.memoir_preparation import Chapter, support_line, told, zone_line
from app.domain.zone_planning import with_planning, zone_figures
from app.schemas.drafting import ChapterOut, MatrixOut
from app.services import bid_answers, company_word, credits
from app.services.assistant import follow
from app.services.company_data import cited_references, company_data
from app.services.jobs import set_job_status
from app.services.knowledge import search_chunks
from app.services.memoir_editing import add_revision, mark_review_stale, settle_changes
from app.workers.queue import DRAFT_JOB_TIMEOUT_SECONDS, JobQueue

logger = logging.getLogger("pilao.memoir")
JOB_SECTION = "draft_memoir_section"
JOB_CONFORMITY = "memoir_conformity"
JOB_PREPARE = "prepare_memoir"
JOB_REVIEW = "review_memoir"
QUEUE_DOWN = "File d'attente indisponible."
CHAPTER_PROMPT = "generation_memoire_chapitre"
MATRIX_PROMPT = "matrice_conformite"
EXCERPTS_PER_CHAPTER = 6
# 3 attempts of at most DRAFT_JOB_TIMEOUT_SECONDS each, plus the retry intervals (60 s, 300 s)
SECTION_STALE_AFTER = timedelta(seconds=4 * DRAFT_JOB_TIMEOUT_SECONDS)
SECTION_INTERRUPTED = "La rédaction de ce chapitre s'est interrompue. Relancez-la."


def tag_safe(text: str) -> str:
    """Data inside our XML-like tags must not be able to close them (prompt injection)."""
    return re.sub(
        r"</?\s*(excerpt|requirements|company_data|company_excerpts|references|tender|section|memoir|previous|marker|sentence|chapter|passage|comment|market|company_comments|facts|figures|outline|preparation)",
        "‹",
        text,
    )


# ---------- inputs: only the company's own, confirmed data (CLAUDE.md §5.1 / §5.3) --------


def company_data_for_bid(db: Session, org: Organization, bid: Bid) -> dict[str, Any]:
    """The company's facts, plus the hours it typed in this dossier's price files (ADR-049):
    its own figures for this market, never a price; and what it answered for this dossier
    (ADR-100), which wins over its profile."""
    from app.services.pricing import bid_hours  # pricing reads the DCE: imported when used

    data = company_data(db, org)
    hours = bid_hours(db, bid)
    if hours is not None:
        data["dossier_hours"] = hours
    return bid_answers.told_first(data, bid_answers.answers_of(db, bid).values())


def _requirements(
    db: Session, memoir: Memoir, refs: list[str]
) -> list[tuple[Requirement, str | None]]:
    if not refs:
        return []
    rows = db.execute(
        select(Requirement, DceFile.path)
        .outerjoin(DceFile, DceFile.id == Requirement.source_file_id)
        .where(Requirement.dce_analysis_id == memoir.dce_analysis_id, Requirement.ref.in_(refs))
        .order_by(Requirement.position)
    ).all()
    return [(r, path) for r, path in rows]


SITE_CATEGORIES = ("surface", "schedule", "frequency")
MAX_SITE_FACTS = 25


def _cited(r: Requirement, path: str | None) -> str:
    return f"{tag_safe(r.text)} (source : {path or 'DCE'}{f' p. {r.page}' if r.page else ''})"


def _site_facts(db: Session, memoir: Memoir, own_refs: list[str]) -> str:
    """The site's surfaces, hours and frequencies, for every chapter (never contradicted).

    Without them, a chapter on staff asked for the opening hours that the CCTP gives in a
    requirement attached to another chapter (real-model test, phase 0). The lengths and the
    dates of the works come first, wherever the analysis cites them.
    """
    data = db.get_one(DceAnalysis, memoir.dce_analysis_id).data or {}
    dated = [d for d in calendar(data) if d.ref is None or d.ref not in own_refs]
    known = [*own_refs, *(d.ref for d in dated if d.ref)]
    rows = db.execute(
        select(Requirement, DceFile.path)
        .outerjoin(DceFile, DceFile.id == Requirement.source_file_id)
        .where(
            Requirement.dce_analysis_id == memoir.dce_analysis_id,
            Requirement.category.in_(SITE_CATEGORIES),
            Requirement.ref.not_in(known or [""]),
        )
        .order_by(Requirement.position)
        .limit(MAX_SITE_FACTS)
    ).all()
    lines = [f"- Calendrier : {_told_when(d)}" for d in dated]
    lines += [f"- {_cited(r, path)}" for r, path in rows]
    return "\n".join(lines) or "(aucune donnée de site)"


def _told_when(d: Dated) -> str:
    page = f" p. {d.page}" if d.page else ""
    return f"{tag_safe(d.text)} (source : {tag_safe(d.file or 'DCE')}{page})"


def _written(line: str, item: dict[str, Any]) -> str:
    source = item.get("source") or {}
    page = f" p. {source['page']}" if source.get("page") else ""
    return f"- {tag_safe(line)} (source : {tag_safe(source.get('file') or 'DCE')}{page})"


def _site(data: dict[str, Any]) -> str:
    """The zones and the materials of the DCE, for every chapter: the place, the dates and the
    gestures that make a sentence true here only (ADR-108)."""
    zones = data.get("zones") or []
    lines = [_written(zone_line(z), z) for z in zones]
    lines += [_written(support_line(s), s) for s in data.get("supports") or []]
    figures = tag_safe(zone_figures(zones))
    return "\n".join([*lines, *(["Calculs de Pilao :", figures] if figures else [])])


def chapters_of(db: Session, memoir_id: uuid.UUID) -> list[MemoirSection]:
    return list(
        db.scalars(
            select(MemoirSection)
            .where(MemoirSection.memoir_id == memoir_id)
            .order_by(MemoirSection.position)
        )
    )


def _told(db: Session, memoir: Memoir, section: MemoirSection) -> str:
    """What this chapter is given of the preparation (ADR-108)."""
    chapters = [Chapter(str(s.id), s.title) for s in chapters_of(db, memoir.id)]
    return tag_safe(told(memoir.preparation, chapters, str(section.id)))


def _shows_planning(memoir: Memoir, section: MemoirSection) -> bool:
    tables = (memoir.preparation or {}).get("tables") or {}
    return bool(tables.get("planning") == str(section.id))


def _listed(requirements: Sequence[tuple[Requirement, str | None]]) -> str:
    return (
        "\n".join(f"- [{r.ref}] {_cited(r, path)}" for r, path in requirements)
        or "(aucune exigence rattachée à ce chapitre)"
    )


def chapter_market(db: Session, memoir: Memoir, section: MemoirSection) -> str:
    """What the DCE asks of a chapter and says of the site, as the drafting is given it."""
    refs = section.requirement_refs
    return f"{_listed(_requirements(db, memoir, refs))}\n{_site_facts(db, memoir, refs)}"


def tender_text(db: Session, memoir: Memoir) -> str:
    """Every page of the DCE the memoir answers, and the names of its files: what is written
    there is no invention."""
    rows = db.execute(
        select(DceFile.path, DcePage.text)
        .join(DceAnalysis, DceAnalysis.dce_version_id == DceFile.dce_version_id)
        .outerjoin(DcePage, DcePage.dce_file_id == DceFile.id)
        .where(DceAnalysis.id == memoir.dce_analysis_id)
    ).all()
    return "\n".join([*dict.fromkeys(path for path, _ in rows), *(t for _, t in rows if t)])


def _amount(value: Any, data: dict[str, Any] | None = None) -> str:
    try:
        return f"{float(value):,.0f} € HT".replace(",", "\u202f")
    except (TypeError, ValueError):
        fa = framework_amounts.from_analysis(data or {})
        return (
            f"non précisé (accord-cadre {framework_amounts.describe(fa)})" if fa else "non précisé"
        )


# ---------- starting -------------------------------------------------------------------------


def start_generation(db: Session, user: User, memoir: Memoir, queue: JobQueue) -> None:
    credits.lock_org(db, memoir.org_id)  # a second click waits here, then finds the first one
    db.refresh(memoir)
    if memoir.status != "draft":
        raise ApiError(
            409,
            "memoir_not_draft",
            "Ce mémoire est déjà rédigé : régénérez un chapitre ou créez une nouvelle version.",
        )
    sections = db.scalars(select(MemoirSection).where(MemoirSection.memoir_id == memoir.id)).all()
    if not sections:
        raise ApiError(422, "empty_outline", "Le plan est vide.")
    memoir.status = "generating"
    for s in sections:
        s.status, s.error = "pending", None
        db.add(Job(kind=JOB_SECTION, ref_id=s.id, org_id=memoir.org_id, status="pending"))
    memoir.preparation = memoir.review = None
    db.add(Job(kind=JOB_PREPARE, ref_id=memoir.id, org_id=memoir.org_id, status="pending"))
    db.add(AuditLog(user_id=user.id, action="generate", entity="memoir", entity_id=memoir.id))
    db.flush()
    credits.charge(  # lot 4: refused (402) without enough credits, nothing is started
        db,
        db.get_one(Organization, memoir.org_id),
        "memoir_generation",
        user_id=user.id,
        bid_id=memoir.bid_id,
        ref_id=memoir.id,
    )
    db.commit()
    try:
        queue.enqueue_prepare_memoir(memoir.id)  # then the chapters (ADR-108)
    except Exception:
        logger.exception("could not enqueue the preparation of memoir %s", memoir.id)
        set_job_status(db, JOB_PREPARE, memoir.id, "error", QUEUE_DOWN)
        db.commit()
        enqueue_sections(db, memoir.id, [s.id for s in sections], queue)


def regenerate_section(
    db: Session,
    user: User,
    section: MemoirSection,
    instruction: str | None,
    add_refs: list[str],
    queue: JobQueue,
) -> None:
    """US-4.4 CA2: same prompt + the user's instruction + the previous version."""
    credits.lock_org(db, section.org_id)  # a second click waits here, then finds the first one
    db.refresh(section)
    memoir = db.get_one(Memoir, section.memoir_id, populate_existing=True)
    if memoir.status == "draft":
        raise ApiError(409, "memoir_not_generated", "Lancez d'abord la rédaction du mémoire.")
    if section.status in ("pending", "generating"):
        # A worker killed mid-job never resets "generating": past every timeout and retry, the
        # chapter is closed (its credits come back) and can be relaunched.
        if section.updated_at >= datetime.now(UTC) - SECTION_STALE_AFTER:
            raise ApiError(409, "section_busy", "Ce chapitre est en cours de rédaction.")
        close_stale_section(db, section)
    # lot 4: relaunching a failed chapter is free while its failure kept the credits
    free = section.id in credits.free_relaunches(db, memoir.id, [section])
    if add_refs:
        known = set(
            db.scalars(
                select(Requirement.ref).where(Requirement.dce_analysis_id == memoir.dce_analysis_id)
            )
        )
        unknown = sorted(set(add_refs) - known)
        if unknown:
            raise ApiError(422, "unknown_requirement", f"Exigence inconnue : {', '.join(unknown)}.")
        section.requirement_refs = list(dict.fromkeys([*section.requirement_refs, *add_refs]))
    section.status, section.error, section.instruction = (
        "pending",
        None,
        (instruction or "").strip() or None,
    )
    memoir.status, memoir.conformity_status = "generating", "none"
    mark_review_stale(memoir)
    settle_changes(db, section)
    db.add(Job(kind=JOB_SECTION, ref_id=section.id, org_id=memoir.org_id, status="pending"))
    db.add(
        AuditLog(
            user_id=user.id,
            action="regenerate",
            entity="memoir_section",
            entity_id=section.id,
            meta={"instruction": section.instruction, "added_requirements": add_refs},
        )
    )
    db.flush()
    if not free:
        credits.charge(
            db,
            db.get_one(Organization, memoir.org_id),
            "chapter_regeneration",
            user_id=user.id,
            bid_id=memoir.bid_id,
            ref_id=section.id,
        )
    db.commit()
    enqueue_sections(db, memoir.id, [section.id], queue)


def close_stale_section(db: Session, section: MemoirSection) -> None:
    """A chapter left for dead: shown as failed, its regeneration credits given back (lot 4).
    Caller commits, then calls ``maybe_finish``."""
    section.status, section.error = "error", SECTION_INTERRUPTED
    set_job_status(db, JOB_SECTION, section.id, "error", SECTION_INTERRUPTED)


def enqueue_sections(
    db: Session, memoir_id: uuid.UUID, ids: Sequence[uuid.UUID], queue: JobQueue
) -> None:
    for section_id in ids:
        try:
            queue.enqueue_draft_section(section_id)
        except Exception:
            logger.exception("could not enqueue section %s", section_id)
            section = db.get_one(MemoirSection, section_id)
            section.status, section.error = (
                "error",
                "File d'attente indisponible : relancez ce chapitre.",
            )
            set_job_status(db, JOB_SECTION, section_id, "error", section.error)
            db.commit()
    maybe_finish(db, memoir_id, queue)


# ---------- drafting one chapter (worker) ----------------------------------------------------


def run_draft_section(
    db: Session, section_id: uuid.UUID, embedder: Embedder, queue: JobQueue
) -> None:
    section = db.get(MemoirSection, section_id)
    if section is None or section.status not in ("pending", "generating"):
        return  # closed for dead (and refunded) meanwhile: never write it
    scope_session(db, section.org_id)
    memoir = db.get_one(Memoir, section.memoir_id)
    analysis = db.get_one(DceAnalysis, memoir.dce_analysis_id)
    bid = db.get_one(Bid, memoir.bid_id)
    org = db.get_one(Organization, section.org_id)
    section.status = "generating"
    set_job_status(db, JOB_SECTION, section_id, "running")
    db.commit()

    data: dict[str, Any] = analysis.data or {}
    key_info = data.get("key_info") or {}
    requirements = _requirements(db, memoir, section.requirement_refs)
    req_block = _listed(requirements)
    site = _site_facts(db, memoir, section.requirement_refs)
    if places := _site(data):
        site = f"{places}\n{site}"
    query = " ".join([section.title, *(r.text for r, _ in requirements)])
    try:
        hits = search_chunks(db, org, embedder, query, EXCERPTS_PER_CHAPTER)
    except (EmbeddingError, llm.LlmBudgetExceeded):
        hits = []  # the chapter is still drafted, from structured data only
    excerpts = {str(c.id): (c, title) for c, title, _ in hits}
    excerpt_block = (
        "\n".join(
            f'<excerpt id="{c.id}" source="{tag_safe(title)}{f" p. {c.page_from}" if c.page_from else ""}">\n{tag_safe(c.content)}\n</excerpt>'
            for c, title, _ in hits
        )
        or "(aucun extrait : la base documentaire est vide ou rien n'y correspond)"
    )
    company = company_data_for_bid(db, org, bid)
    references = cited_references(db, memoir.reference_ids)
    instruction = ""
    if section.instruction or section.content_md:
        instruction = (
            "Nouvelle version de ce chapitre. Consigne de l'entreprise : "
            f"{tag_safe(section.instruction or 'améliorer le chapitre')}\n<previous>\n{tag_safe(section.content_md or '')}\n</previous>"
        )

    # ADR-075, ADR-078: about the tender, then about this chapter in an earlier version
    comments = tag_safe(
        company_word.said(db, bid.id).text + company_word.said_of_chapter(db, bid.id, section.title)
    )
    prompt = load_prompt(CHAPTER_PROMPT)
    title_value = (key_info.get("title") or {}).get("value") or bid.title
    system, user = prompt.render(
        tender_title=tag_safe(str(title_value)),
        buyer_name=tag_safe(bid.buyer_name or "non précisé"),
        duration=tag_safe(str((key_info.get("duration") or {}).get("value") or "non précisée")),
        amount=_amount((key_info.get("estimated_amount_eur_ht") or {}).get("value"), data),
        site_facts=site,
        company_comments=comments,
        preparation=_told(db, memoir, section),
        criterion=section.criterion_ref or "non précisé",
        weight=str(section.criterion_weight) if section.criterion_weight is not None else "?",
        section_title=section.title,
        word_budget=str(section.word_budget),
        requirements=req_block,
        company_structured_json=json.dumps(company, ensure_ascii=False, indent=1),
        company_excerpts=excerpt_block,
        references_json=json.dumps(references, ensure_ascii=False, indent=1),
        instruction=instruction,
    )
    try:
        result = llm.complete(
            db,
            org_id=org.id,
            # a new version of a chapter has its own task: its real cost (lot 4)
            task="memoir_regeneration" if instruction else "memoir_generation",
            bid_id=bid.id,
            prompt_version=prompt.version,
            messages=[{"role": "system", "content": system}, {"role": "user", "content": user}],
            response_model=ChapterOut,
            max_tokens=max(2000, section.word_budget * 3),
        )
    except llm.LlmProviderError:
        _fail_section(
            db,
            section_id,
            "Service d'IA indisponible, nouvelle tentative en cours.",
            retrying=True,
            queue=queue,
        )
        raise
    except llm.LlmError as exc:
        _fail_section(db, section_id, str(exc), retrying=False, queue=queue)
        return

    out = result.data
    markdown = force_title(with_calendar(out.markdown, calendar(data)), section.title)
    if _shows_planning(memoir, section):
        markdown = with_planning(markdown, data.get("zones") or [])
    # What the model was given, as facts: an id in the tags is not a fact (a uuid can start
    # with "37"), the user's instruction is (« précisez nos 12 agents »).
    context = "\n".join(
        [
            req_block,
            site,
            *(f"{title} {c.content}" for c, title, _ in hits),
            json.dumps(company, ensure_ascii=False),
            json.dumps(references, ensure_ascii=False),
            str(title_value),
            bid.buyer_name or "",
            section.title,
            section.instruction or "",
            comments,
        ]
    )
    flags = check_chapter(
        markdown, context, out.commitments, section.word_budget, tender_text(db, memoir)
    )
    # The drawer the model gave each missing item (« Ce qu'il manque », ADR-048)
    drawers = {marker_key(t.text): t.kind for t in out.to_complete if t.kind}
    flags = [
        replace(f, kind=drawers.get(marker_key(f.text))) if f.type == "to_complete" else f
        for f in flags
    ]
    fresh = db.get(MemoirSection, section_id, populate_existing=True, with_for_update=True)
    if fresh is None:  # memoir deleted meanwhile
        db.commit()
        return
    fresh.content_md = markdown
    fresh.covered_refs = [
        r for r in dict.fromkeys(out.covered_requirements) if r in fresh.requirement_refs
    ]
    fresh.sources = [
        {
            "chunk_id": s.excerpt_id,
            "document": excerpts[s.excerpt_id][1],
            "page": excerpts[s.excerpt_id][0].page_from,
            "used_for": s.used_for[:300],
        }
        for s in out.sources
        if s.excerpt_id in excerpts  # an unknown excerpt id is dropped, never shown
    ]
    fresh.flags = flag_dicts(flags)
    fresh.generated_by_model, fresh.prompt_version = result.model, prompt.version
    add_revision(db, fresh, "generated", None, instruction=fresh.instruction)
    fresh.status, fresh.error, fresh.edited_by_user, fresh.instruction = "ready", None, False, None
    set_job_status(db, JOB_SECTION, section_id, "done")
    follow.tell(db, section_id, f"Le chapitre « {fresh.title} » est rédigé : à relire.")
    db.commit()
    maybe_finish(db, fresh.memoir_id, queue)


def _fail_section(
    db: Session, section_id: uuid.UUID, message: str, retrying: bool, queue: JobQueue
) -> None:
    db.rollback()
    section = db.get(MemoirSection, section_id, populate_existing=True)
    if section is None:
        db.commit()
        return
    section.status = "generating" if retrying else "error"  # a retry is scheduled: not finished
    section.error = message
    set_job_status(db, JOB_SECTION, section_id, "pending" if retrying else "error", message)
    if not retrying:
        follow.tell(db, section_id, f"Le chapitre « {section.title} » n'a pas pu être rédigé.")
    db.commit()
    if not retrying:
        maybe_finish(db, section.memoir_id, queue)


def _finished(statuses: list[str]) -> str:
    failed = sum(s == "error" for s in statuses)
    if not failed:
        return "Le mémoire est rédigé : relisez-le, et complétez ce qui manque."
    if failed == len(statuses):
        return "La rédaction du mémoire n'a pas abouti : relancez-la dans l'étape Mémoire."
    chapters = "1 chapitre est" if failed == 1 else f"{failed} chapitres sont"
    return f"Le mémoire est rédigé, mais {chapters} à relancer dans l'étape Mémoire."


def maybe_finish(db: Session, memoir_id: uuid.UUID, queue: JobQueue) -> None:
    """When no chapter is still being drafted, the memoir is ready (and the matrix starts)."""
    memoir = db.get(Memoir, memoir_id, populate_existing=True, with_for_update=True)  # serialize
    if memoir is None or memoir.status != "generating":
        db.commit()
        return
    statuses = list(
        db.scalars(select(MemoirSection.status).where(MemoirSection.memoir_id == memoir_id))
    )
    if any(s in ("pending", "generating") for s in statuses):
        db.commit()
        return
    memoir.status = "ready"
    if all(s == "error" for s in statuses) and not db.scalar(
        select(MemoirSection.id).where(
            MemoirSection.memoir_id == memoir_id, MemoirSection.content_md.is_not(None)
        )
    ):  # lot 4: nothing was ever written, the drafting gives its credits back
        credits.refund_latest(db, "memoir_generation", memoir_id, None, credits.DRAFTING_REFUND)
    start = all(s == "ready" for s in statuses)
    follow.tell(db, memoir_id, _finished(statuses))  # asked to the assistant (ADR-077)
    if start:
        memoir.conformity_status, memoir.conformity_error = "pending", None
        db.add(Job(kind=JOB_CONFORMITY, ref_id=memoir.id, org_id=memoir.org_id, status="pending"))
    # read once by someone else; after a new version of a chapter, on a click only
    first = start and memoir.review_status == "none"
    if first:
        _review_waits(db, memoir)
    db.commit()
    if first:
        enqueue_review(db, memoir_id, queue)
    if start:
        try:
            queue.enqueue_conformity(memoir_id)
        except Exception:
            logger.exception("could not enqueue conformity of %s", memoir_id)
            memoir.conformity_status, memoir.conformity_error = "error", QUEUE_DOWN
            db.commit()


def _review_waits(db: Session, memoir: Memoir) -> None:
    memoir.review_status, memoir.review_error = "pending", None
    db.add(Job(kind=JOB_REVIEW, ref_id=memoir.id, org_id=memoir.org_id, status="pending"))


def enqueue_review(db: Session, memoir_id: uuid.UUID, queue: JobQueue) -> None:
    try:
        queue.enqueue_review_memoir(memoir_id)
    except Exception:
        logger.exception("could not enqueue the reading of memoir %s", memoir_id)
        memoir = db.get_one(Memoir, memoir_id)
        memoir.review_status, memoir.review_error = "error", QUEUE_DOWN
        set_job_status(db, JOB_REVIEW, memoir_id, "error", QUEUE_DOWN)
        db.commit()


def request_review(db: Session, memoir: Memoir, queue: JobQueue) -> None:
    """« Relire de nouveau »: only a memoir that changed since is worth another reading."""
    db.refresh(memoir, with_for_update=True)  # a second click waits here
    if memoir.status not in ("ready", "exported"):
        raise ApiError(409, "memoir_busy", "Le mémoire n'est pas encore rédigé.")
    if memoir.review_status == "pending":
        raise ApiError(409, "review_running", "La relecture est déjà en cours.")
    if memoir.review_status == "ready":
        raise ApiError(409, "review_up_to_date", "Le mémoire n'a pas changé depuis sa relecture.")
    _review_waits(db, memoir)
    db.commit()
    enqueue_review(db, memoir.id, queue)


# ---------- conformity matrix (worker) ------------------------------------------------------


def _squash(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip().lower()


def request_conformity(db: Session, memoir: Memoir, queue: JobQueue) -> None:
    if memoir.status not in ("ready", "exported"):
        raise ApiError(409, "memoir_busy", "Le mémoire n'est pas encore rédigé.")
    if memoir.conformity_status == "pending":
        raise ApiError(409, "conformity_running", "La vérification est déjà en cours.")
    memoir.conformity_status, memoir.conformity_error = "pending", None
    db.add(Job(kind=JOB_CONFORMITY, ref_id=memoir.id, org_id=memoir.org_id, status="pending"))
    db.commit()
    queue.enqueue_conformity(memoir.id)


def run_conformity(db: Session, memoir_id: uuid.UUID) -> None:
    memoir = db.get(Memoir, memoir_id)
    if memoir is None:
        return
    scope_session(db, memoir.org_id)
    set_job_status(db, JOB_CONFORMITY, memoir_id, "running")
    db.commit()
    sections = db.scalars(
        select(MemoirSection)
        .where(MemoirSection.memoir_id == memoir_id)
        .order_by(MemoirSection.position)
    ).all()
    requirements = db.scalars(
        select(Requirement)
        .where(Requirement.dce_analysis_id == memoir.dce_analysis_id)
        .order_by(Requirement.position)
    ).all()
    by_ref = {r.ref: r for r in requirements}
    texts = {str(s.id): _squash(s.content_md or "") for s in sections}
    checked = {s.id: s.revision for s in sections}
    items: dict[str, dict[str, Any]] = {}
    error: str | None = None
    if requirements:
        prompt = load_prompt(MATRIX_PROMPT)
        system, user = prompt.render(
            requirements="\n".join(f"- [{r.ref}] {tag_safe(r.text)}" for r in requirements),
            sections="\n".join(
                f'<section id="{s.id}" title="{tag_safe(s.title)}">\n{tag_safe(s.content_md or "")}\n</section>'
                for s in sections
            ),
        )
        try:
            result = llm.complete(
                db,
                org_id=memoir.org_id,
                task="memoir_generation",
                bid_id=memoir.bid_id,
                prompt_version=prompt.version,
                messages=[{"role": "system", "content": system}, {"role": "user", "content": user}],
                response_model=MatrixOut,
                max_tokens=8000,
            )
            for item in result.data.items:
                if item.requirement_ref not in by_ref or item.requirement_ref in items:
                    continue
                status, comment, section_id = item.status, item.comment, item.section_id
                excerpt = (item.excerpt or "").strip() or None
                if section_id not in texts:
                    section_id = None
                if excerpt:
                    home = [sid for sid, t in texts.items() if _squash(excerpt) in t]
                    if home:
                        section_id = section_id if section_id in home else home[0]
                    else:  # the model "quoted" something the memoir does not say
                        excerpt = None
                        if status == "covered":
                            status, comment = "partial", "Extrait cité introuvable : à vérifier."
                elif status == "covered":  # "covered" needs a quote from the memoir as proof
                    status, comment = "partial", "Aucun extrait cité : à vérifier."
                items[item.requirement_ref] = {
                    "status": status,
                    "section_id": section_id,
                    "excerpt": excerpt,
                    "comment": comment,
                    "method": "ai",
                }
        except llm.LlmProviderError:
            memoir_fresh = db.get_one(Memoir, memoir_id, populate_existing=True)
            memoir_fresh.conformity_error = (
                "Service d'IA indisponible, nouvelle tentative en cours."
            )
            db.commit()
            raise
        except llm.LlmError as exc:
            error = (
                f"Vérification automatique impossible ({exc}) : statuts déclarés par les chapitres."
            )

    # Fallback / completion: what each chapter declares it covers (never "covered" by default).
    declared = {ref: s for s in sections for ref in s.covered_refs}
    for r in requirements:
        if r.ref not in items:
            s = declared.get(r.ref)
            items[r.ref] = {
                "status": "partial" if s else "missing",
                "section_id": str(s.id) if s else None,
                "excerpt": None,
                "comment": (
                    "Déclarée traitée par le chapitre, non vérifiée."
                    if s
                    else "Non traitée dans le mémoire."
                ),
                "method": "declared",
            }
    for old in db.scalars(select(ConformityItem).where(ConformityItem.memoir_id == memoir_id)):
        db.delete(old)
    db.flush()
    for ref, entry in items.items():
        db.add(
            ConformityItem(
                memoir_id=memoir_id,
                requirement_id=by_ref[ref].id,
                section_id=uuid.UUID(entry["section_id"]) if entry["section_id"] else None,
                status=entry["status"],
                excerpt=(entry["excerpt"] or "")[:500] or None,
                comment=(entry["comment"] or "")[:500] or None,
                method=entry["method"],
            )
        )
    memoir = db.get_one(Memoir, memoir_id, populate_existing=True)
    now = {
        section_id: revision
        for section_id, revision in db.execute(
            select(MemoirSection.id, MemoirSection.revision).where(
                MemoirSection.memoir_id == memoir_id
            )
        )
    }
    # A chapter edited while the matrix was computed: the result is already outdated.
    memoir.conformity_status = "ready" if now == checked else "stale"
    memoir.conformity_error = error
    set_job_status(db, JOB_CONFORMITY, memoir_id, "done")
    db.commit()
