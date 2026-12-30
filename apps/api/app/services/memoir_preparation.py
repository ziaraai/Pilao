"""The preparation of a memoir (ADR-108): one call to the AI before the chapters, once.

It never holds the memoir back: when the AI does not answer, the chapters are written from the
same facts, without it."""

import json
import logging
import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.ai import llm
from app.ai.prompts import load_prompt
from app.core.tenancy import scope_session
from app.db.models import (
    Bid,
    CompanyFact,
    DceAnalysis,
    DceFile,
    Memoir,
    MemoirSection,
    Organization,
    PriceSheet,
    Requirement,
)
from app.domain.memoir_preparation import Chapter, checked, facts_of
from app.domain.zone_planning import dated, zone_figures
from app.schemas.drafting import PreparationOut
from app.services import bid_answers, company_word
from app.services import company_data as facts_svc
from app.services.jobs import set_job_status
from app.services.memoir_drafting import (
    JOB_PREPARE,
    chapters_of,
    company_data_for_bid,
    enqueue_sections,
    tag_safe,
    tender_text,
)
from app.workers.queue import JobQueue, will_retry

logger = logging.getLogger("pilao.memoir")
PROMPT, TASK = "preparation_memoire", "memoir_preparation"
MAX_PRICE_LINES = 60
MAX_OUTPUT_TOKENS = 8_000


def _requirements(db: Session, memoir: Memoir) -> list[tuple[str, str | None, int | None]]:
    rows = db.execute(
        select(Requirement.text, DceFile.path, Requirement.page)
        .outerjoin(DceFile, DceFile.id == Requirement.source_file_id)
        .where(Requirement.dce_analysis_id == memoir.dce_analysis_id)
        .order_by(Requirement.position)
    )
    return [(text, path, page) for text, path, page in rows]


def _price_lines(db: Session, bid: Bid) -> list[str]:
    """What the buyer's price file asks to price: its rubriques and its lines, no price."""
    sheets = db.scalars(
        select(PriceSheet)
        .where(PriceSheet.bid_id == bid.id, PriceSheet.status == "ready")
        .order_by(PriceSheet.created_at)
    )
    lines = [
        " / ".join(x for x in (line.get("section"), line.get("label")) if x)
        for sheet in sheets
        for line in sheet.lines
        if line.get("section") not in (sheet.excluded_sections or [])
    ]
    return list(dict.fromkeys(lines))[:MAX_PRICE_LINES]


def _outline(sections: list[MemoirSection]) -> str:
    def line(n: int, s: MemoirSection) -> str:
        weight = f", {s.criterion_weight:g} %" if s.criterion_weight is not None else ""
        criterion = f"critère : {s.criterion_ref}{weight}, " if s.criterion_ref else ""
        return f"Chapitre {n} : « {tag_safe(s.title)} » ({criterion}environ {s.word_budget} mots)"

    return "\n".join(line(n, s) for n, s in enumerate(sections, start=1))


def _tables(company: dict[str, Any], references: list[Any], zones: list[Any]) -> set[str]:
    """The tables the company, or the DCE for the planning, can fill."""
    held = {key for key in ("equipment", "products") if company.get(key)}
    if company.get("human_resources") or company.get("management"):
        held.add("team")
    if references:
        held.add("references")
    if len(dated(zones)) > 1:
        held.add("planning")
    return held | {"controls"}


def _prepare(db: Session, memoir: Memoir) -> dict[str, Any]:
    analysis = db.get_one(DceAnalysis, memoir.dce_analysis_id)
    bid, org = db.get_one(Bid, memoir.bid_id), db.get_one(Organization, memoir.org_id)
    data: dict[str, Any] = analysis.data or {}
    zones = data.get("zones") or []
    sections = chapters_of(db, memoir.id)
    company = company_data_for_bid(db, org, bid)
    references = facts_svc.cited_references(db, memoir.reference_ids)
    comments = tag_safe(company_word.said(db, bid.id).text)
    facts = facts_of(data, _requirements(db, memoir), _price_lines(db, bid))
    title = ((data.get("key_info") or {}).get("title") or {}).get("value") or bid.title
    prompt = load_prompt(PROMPT)
    company_json = json.dumps(company, ensure_ascii=False, indent=1)
    system, user = prompt.render(
        tender_title=tag_safe(str(title)),
        buyer_name=tag_safe(bid.buyer_name or "non précisé"),
        facts=tag_safe("\n".join(f.line for f in facts)) or "(aucun fait relevé)",
        figures=tag_safe(zone_figures(zones)) or "(aucun)",
        company_comments=comments,
        company_structured_json=tag_safe(company_json),
        references_json=tag_safe(json.dumps(references, ensure_ascii=False, indent=1)),
        outline=_outline(sections),
    )
    result = llm.complete(
        db,
        org_id=org.id,
        task=TASK,
        bid_id=bid.id,
        prompt_version=prompt.version,
        messages=[{"role": "system", "content": system}, {"role": "user", "content": user}],
        response_model=PreparationOut,
        max_tokens=MAX_OUTPUT_TOKENS,
    )
    profile = db.scalars(select(CompanyFact).where(CompanyFact.kind == "commitment"))
    held = [*facts_svc.promises_in(profile), *bid_answers.promises_of(db, bid)]
    return checked(
        result.data,
        facts,
        [Chapter(str(s.id), s.title) for s in sections],
        f"{company_json}\n{comments}",
        tender_text(db, memoir),
        held,
        _tables(company, references, zones),
    )


def run_prepare_memoir(db: Session, memoir_id: uuid.UUID, queue: JobQueue) -> None:
    memoir = db.get(Memoir, memoir_id)
    if memoir is None or memoir.status != "generating":
        return
    scope_session(db, memoir.org_id)
    if memoir.preparation is None:
        set_job_status(db, JOB_PREPARE, memoir_id, "running")
        db.commit()
        status, error = "done", None
        try:
            preparation = _prepare(db, memoir)
        except llm.LlmError as exc:
            db.rollback()
            if isinstance(exc, llm.LlmProviderError) and will_retry():
                raise
            logger.warning("memoir %s written without its preparation: %s", memoir_id, exc)
            status, error = "error", str(exc)
        else:
            memoir = db.get(Memoir, memoir_id, populate_existing=True, with_for_update=True)
            if memoir is None:  # deleted meanwhile
                db.commit()
                return
            memoir.preparation = preparation
        set_job_status(db, JOB_PREPARE, memoir_id, status, error)
        db.commit()
    waiting = set(
        db.scalars(
            update(MemoirSection)
            .where(MemoirSection.memoir_id == memoir_id, MemoirSection.status == "pending")
            .values(updated_at=datetime.now(UTC))  # the time of a chapter starts now
            .returning(MemoirSection.id)
        )
    )
    db.commit()
    order = {
        s.id: s.position
        for s in db.scalars(select(MemoirSection).where(MemoirSection.memoir_id == memoir_id))
    }
    enqueue_sections(db, memoir_id, sorted(waiting, key=order.__getitem__), queue)
