"""The memoir read by someone who did not write it (ADR-108): one call to the AI once every
chapter is written, then on a click. It changes nothing in the text and holds nothing back."""

import json
import logging
import uuid
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ai import llm
from app.ai.prompts import load_prompt
from app.core.tenancy import scope_session
from app.db.models import (
    Bid,
    DceAnalysis,
    DocumentChunk,
    Memoir,
    MemoirSection,
    Organization,
)
from app.domain.memoir_review import Finding, Text, checked, grid, to_correct
from app.schemas.drafting import ReviewOut
from app.services import company_data as facts_svc
from app.services.jobs import set_job_status
from app.services.memoir_drafting import JOB_REVIEW, chapters_of, company_data_for_bid, tag_safe
from app.workers.queue import will_retry

logger = logging.getLogger("pilao.memoir")
PROMPT, TASK = "correcteur_memoire", "memoir_review"
MAX_OUTPUT_TOKENS = 6_000
FAILED = "La relecture n'a pas abouti : relancez-la."


def _texts(sections: list[MemoirSection]) -> list[Text]:
    return [Text(str(s.id), s.title, s.content_md or "") for s in sections]


def _excerpts(db: Session, sections: list[MemoirSection]) -> str:
    """The company's own passages the chapters say they were written from."""
    ids: list[uuid.UUID] = []
    for source in (x for s in sections for x in s.sources):
        try:
            ids.append(uuid.UUID(str(source.get("chunk_id"))))
        except ValueError:
            continue
    chunks = db.scalars(
        select(DocumentChunk)
        .where(DocumentChunk.id.in_(ids), DocumentChunk.source_type == "knowledge")
        .order_by(DocumentChunk.source_id, DocumentChunk.position)
    )
    return "\n\n".join(tag_safe(c.content) for c in chunks) or "(aucun)"


def _read(db: Session, memoir: Memoir, sections: list[MemoirSection]) -> dict[str, Any]:
    bid, org = db.get_one(Bid, memoir.bid_id), db.get_one(Organization, memoir.org_id)
    data: dict[str, Any] = db.get_one(DceAnalysis, memoir.dce_analysis_id).data or {}
    criteria = grid(data.get("award_criteria") or [])
    title = ((data.get("key_info") or {}).get("title") or {}).get("value") or bid.title
    company = company_data_for_bid(db, org, bid)
    references = facts_svc.cited_references(db, memoir.reference_ids)
    prompt = load_prompt(PROMPT)
    system, user = prompt.render(
        tender_title=tag_safe(str(title)),
        criteria=tag_safe("\n".join(f"{n}. {name}" for n, name in enumerate(criteria, start=1))),
        sections="\n".join(
            f'<section title="{tag_safe(s.title)}">\n{tag_safe(s.content_md or "")}\n</section>'
            for s in sections
        ),
        company_structured_json=tag_safe(json.dumps(company, ensure_ascii=False, indent=1)),
        company_excerpts=_excerpts(db, sections),
        references_json=tag_safe(json.dumps(references, ensure_ascii=False, indent=1)),
    )
    result = llm.complete(
        db,
        org_id=org.id,
        task=TASK,
        bid_id=bid.id,
        prompt_version=prompt.version,
        messages=[{"role": "system", "content": system}, {"role": "user", "content": user}],
        response_model=ReviewOut,
        max_tokens=MAX_OUTPUT_TOKENS,
    )
    return checked(result.data, _texts(sections), criteria)


def run_review_memoir(db: Session, memoir_id: uuid.UUID) -> None:
    memoir = db.get(Memoir, memoir_id)
    if memoir is None or memoir.review_status != "pending":
        return
    scope_session(db, memoir.org_id)
    set_job_status(db, JOB_REVIEW, memoir_id, "running")
    db.commit()
    sections = chapters_of(db, memoir_id)
    read = {s.id: s.revision for s in sections}
    review, error = None, None
    try:
        review = _read(db, memoir, sections)
    except llm.LlmError as exc:
        db.rollback()
        if isinstance(exc, llm.LlmProviderError) and will_retry():
            raise
        logger.warning("memoir %s could not be read again: %s", memoir_id, exc)
        error = FAILED
    fresh = db.get(Memoir, memoir_id, populate_existing=True, with_for_update=True)
    if fresh is None:  # deleted meanwhile
        db.commit()
        return
    if review is not None:
        now = {s.id: s.revision for s in chapters_of(db, memoir_id)}
        fresh.review = review
        # a chapter changed while it was read: what is said of it may be past
        fresh.review_status = "ready" if now == read else "stale"
    else:
        fresh.review_status = "error"
    fresh.review_error = error
    set_job_status(db, JOB_REVIEW, memoir_id, "error" if error else "done", error)
    db.commit()


def findings_of(memoir: Memoir, sections: list[MemoirSection]) -> list[Finding]:
    """What is left to correct in the text as it is now, with or without the AI's reading."""
    return to_correct((memoir.review or {}).get("findings", []), _texts(sections))
