"""Comments on the analysis of a DCE (ADR-068).

The company says what is wrong with one point; the AI reads the DCE again for that point only
(paid, in the background) and the point is corrected in place, with its page. When the DCE says
otherwise nothing moves until the company insists. What it said is given to every later analysis
of the dossier, which says what became of it (``comment_carry``, ADR-074).
"""

import json
import logging
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ai import llm
from app.ai.prompts import load_prompt
from app.core.errors import ApiError
from app.core.tenancy import scope_session
from app.db.models import (
    AnalysisComment,
    AuditLog,
    Bid,
    DceAnalysis,
    DceVersion,
    Job,
    Memoir,
    MemoirSection,
    Organization,
    Requirement,
    User,
)
from app.domain import analysis_points as points
from app.domain.analysis_diff import where
from app.domain.dce import normalize
from app.schemas.bids import AnalysisCommentIn
from app.schemas.dce_analysis import DceAnalysisData, PointReview, Source
from app.services import bid_facts, bid_lots, credits
from app.services import dce_analysis as analysis_svc
from app.services.assistant import follow
from app.services.company_word import bare, comments_of, said, tagless
from app.services.dce_analysis import Doc
from app.services.jobs import set_job_status
from app.workers.queue import JobQueue

logger = logging.getLogger("pilao.analysis_comments")

JOB = "review_point"
TASK = "point_review"
ACTION = "point_review"
PROMPT = "relecture_point"
STALE_AFTER = timedelta(minutes=15)  # past the queue's timeout (600 s): the reading is dead
MAX_CHARS = 120_000  # the pages about the point first, then as much of the DCE as fits
MAX_OUTPUT_TOKENS = 8_000

QUEUE_DOWN = "File d'attente indisponible : envoyez votre commentaire de nouveau."
PROVIDER_DOWN = "Service d'IA indisponible : envoyez votre commentaire de nouveau."
FAILED = "La relecture n'a pas abouti : envoyez votre commentaire de nouveau."
INTERRUPTED = "La relecture a été interrompue : envoyez votre commentaire de nouveau."
REDONE = "L'analyse a été refaite pendant la relecture : commentez le point de nouveau."
NOT_READY = "L'analyse n'est pas prête : attendez sa fin pour la commenter."
GONE = "Ce point a changé depuis : rechargez la page."
READING = "Ce point est déjà en relecture : attendez sa fin."
CHANGED_SINCE = (
    "Ce point a été corrigé de nouveau depuis : annulez d'abord la correction la plus récente."
)
WHOLE = "Ce commentaire porte sur toute l'analyse : relancez l'analyse pour l'appliquer."
SETTLED = "Ce commentaire est déjà pris en compte."
NO_PAGE = (
    "Gardé d'après votre commentaire : Pilao n'a pas retrouvé la page du DCE qui le dit."
    " Vérifiez avant de vous engager."
)
NO_OTHER_PAGE = (
    "Gardé d'après votre commentaire : Pilao n'a trouvé aucune page du DCE qui dise le contraire."
)

_SOURCE = '"source": {"file": "RC.pdf", "page": 4}'
_TEXT = '{"value": "…", ' + _SOURCE + "}"
SHAPES = {
    "amount": '{"estimated_amount_eur_ht": {"value": 120000, ' + _SOURCE + "} ou null,"
    ' "framework_amounts": {"minimum_eur_ht": 80000, "maximum_eur_ht": 170000,'
    ' "period": "year" ou "contract" ou null, ' + _SOURCE + "} ou null}",
    "submission_deadline": '{"value": "2026-11-18T12:00:00+01:00", ' + _SOURCE + "}",
    "questions_deadline": '{"value": "2026-11-08", ' + _SOURCE + "}",
    "lots": '[{"number": "1", "title": "…", "estimated_amount_eur_ht": null, ' + _SOURCE + "}]",
    "site_visit": '{"mandatory": true ou false ou null, "dates": ["2026-11-05"],'
    ' "details": "…" ou null, ' + _SOURCE + "}",
    "award_criteria": '[{"name": "…", "weight_pct": 60,'
    ' "subcriteria": [{"name": "…", "weight_pct": 20}], ' + _SOURCE + "}]",
    "memoir_requirements": '{"imposed_outline": ["…"], "response_template_provided": true ou'
    ' false ou null, "max_pages": 30 ou null, "format_constraints": "…" ou null, ' + _SOURCE + "}",
    "required_documents": '{"name": "…", "phase": "candidature" ou "offre",'
    ' "compliance_kind": null, ' + _SOURCE + "}",
    "requirements": '{"text": "…", "category": "frequency" ou "surface" ou "product" ou'
    ' "schedule" ou "staff" ou "equipment" ou "quality" ou "safety" ou "environment" ou'
    ' "reporting" ou "other", "importance": "mandatory" ou "expected" ou "nice_to_have", '
    + _SOURCE
    + "}",
    "watch_points": '{"title": "8 mots au plus", "text": "…",'
    ' "severity": "info" ou "warning" ou "blocking", ' + _SOURCE + "}",
}
TASK_POINT = "Relis ce point dans le DCE et dis ce qui change."
TASK_FORGOTTEN = (
    "L'entreprise signale **un oubli** : cherche dans le DCE ce qu'elle décrit. Si tu le trouves,"
    " `verdict` vaut `confirmed` et `value` est le nouveau point de vigilance. Si tu ne le trouves"
    " pas, `verdict` vaut `silent`."
)


# ---------- what the AI reads --------------------------------------------------------------


def _sources(value: Any) -> set[tuple[str, int]]:
    """The pages a value already cites: verified by the analysis, they stay valid sources."""
    if isinstance(value, list):
        return set().union(*(_sources(v) for v in value))
    if not isinstance(value, dict):
        return set()
    own = {(value["file"], value.get("page") or 1)} if isinstance(value.get("file"), str) else set()
    return own.union(*(_sources(v) for v in value.values()))


def pick_pages(
    docs: list[Doc], near: set[tuple[str, int]], words: set[str], budget: int
) -> tuple[list[tuple[Doc, list[tuple[int, str]]]], bool]:
    """The pages to read again: the ones the point cites and their neighbours, then the ones with
    the most of its words, in the DCE's order; and whether some were left out."""
    if sum(d.size for d in docs) <= budget:
        return [(d, d.pages) for d in docs], False
    ranked = []
    for n, doc in enumerate(docs):
        for page, text in doc.pages:
            close = any(name == doc.name and abs(page - p) <= 1 for name, p in near)
            held = len(words & set(normalize(text).split()))
            ranked.append(((not close, -held, n, page), n, page, text))
    room, kept = budget, set()
    for _, n, page, text in sorted(ranked):
        if len(text) <= room:
            kept.add((n, page))
            room -= len(text)
    picked = [
        (doc, [(page, text) for page, text in doc.pages if (n, page) in kept])
        for n, doc in enumerate(docs)
    ]
    return [(doc, pages) for doc, pages in picked if pages], True


def _market(data: dict[str, Any]) -> str:
    info = data.get("key_info") or {}
    return json.dumps(
        bare({k: info.get(k) for k in ("title", "buyer_name", "lots")}), ensure_ascii=False
    )


# ---------- asking -------------------------------------------------------------------------


def _latest(db: Session, bid: Bid, lock: bool = False) -> DceAnalysis | None:
    query = (
        select(DceAnalysis)
        .where(DceAnalysis.bid_id == bid.id)
        .order_by(DceAnalysis.created_at.desc())
        .limit(1)
    )
    if lock:
        query = query.with_for_update().execution_options(populate_existing=True)
    return db.scalars(query).first()


def _ready(db: Session, bid: Bid, lock: bool = False) -> DceAnalysis:
    analysis = _latest(db, bid, lock)
    if analysis is None:
        raise ApiError(404, "not_found", "Aucune analyse pour ce dossier.")
    if analysis.status != "ready" or analysis.data is None:
        raise ApiError(409, "analysis_not_ready", NOT_READY)
    return analysis


def _audit(db: Session, user: User, action: str, comment: AnalysisComment) -> None:
    db.add(
        AuditLog(
            user_id=user.id,
            action=action,
            entity="bid",
            entity_id=comment.bid_id,
            meta={"point": comment.point, "label": comment.label},
        )
    )


def ensure_idle(db: Session, bid: Bid) -> None:
    """No whole analysis while a point is read again: its correction would be lost."""
    for comment in comments_of(db, bid.id):
        if comment.status != "reading":
            continue
        if comment.updated_at >= datetime.now(UTC) - STALE_AFTER:
            raise ApiError(
                409,
                "comments_reading",
                "Un point est en relecture : attendez sa fin pour relancer toute l'analyse.",
            )
        close_stale(db, comment)


def note(db: Session, user: User, bid: Bid, text: str) -> AnalysisComment:
    """A comment on the whole analysis, which runs again with it. Flushed, not committed."""
    comment = AnalysisComment(
        org_id=bid.org_id,
        bid_id=bid.id,
        created_by=user.id,
        point=points.ALL,
        label=points.ALL_LABEL,
        text=text,
        status="done",
        verdict="noted",
    )
    db.add(comment)
    bid_lots.follow_comment(bid, comment, _last_read(db, bid))
    db.flush()
    _audit(db, user, "comment_analysis", comment)
    return comment


def _last_read(db: Session, bid: Bid) -> dict[str, Any] | None:
    return db.scalars(
        select(DceAnalysis.data)
        .where(DceAnalysis.bid_id == bid.id, DceAnalysis.status == "ready")
        .order_by(DceAnalysis.created_at.desc())
    ).first()


def relaunch(
    db: Session, user: User, bid: Bid, comment: str | None, queue: JobQueue
) -> DceAnalysis:
    """The whole analysis again, with the company's comments and the one given here."""
    ensure_idle(db, bid)
    if comment:
        note(db, user, bid, comment)
    try:
        return analysis_svc.rerun(db, bid, queue, user.id)
    except ApiError:
        db.rollback()  # refused: the comment is not kept, who wrote it still has its text
        raise


def ask(
    db: Session,
    user: User,
    bid: Bid,
    data: AnalysisCommentIn,
    queue: JobQueue,
    instead: AnalysisComment | None = None,
) -> AnalysisComment:
    """The AI reads the DCE again for this point now (one credit); ``later``: the comment only
    waits for the next analysis of the whole DCE (free, ADR-074). ``instead``: the note that
    this reading replaces (``validate``)."""
    credits.lock_org(db, bid.org_id)  # a second click waits here, then finds the first one
    analysis = _ready(db, bid)
    assert analysis.data is not None
    try:
        label = points.label_of(analysis.data, data.point, data.item)
        subject = points.read(analysis.data, data.point, data.item) if data.item else None
    except KeyError:
        raise ApiError(409, "point_gone", GONE) from None
    for old in comments_of(db, bid.id):
        if (old.point, old.item) != (data.point, data.item):
            continue
        if old.status == "reading":
            if old.updated_at >= datetime.now(UTC) - STALE_AFTER:
                raise ApiError(409, "point_reading", READING)
            close_stale(db, old)
        if old.status == "error" and old is not instead:
            db.delete(old)  # this one is the new try
    comment = AnalysisComment(
        id=uuid.uuid4(),
        org_id=bid.org_id,
        bid_id=bid.id,
        dce_analysis_id=analysis.id,
        created_by=instead.created_by if instead is not None else user.id,
        point=data.point,
        item=data.item,
        label=label,
        text=data.text,
        status="done" if data.later else "reading",
        verdict="noted" if data.later else None,
        subject=subject,
    )
    db.add(comment)
    if instead is not None:
        db.delete(instead)
    if not data.later:
        db.add(Job(kind=JOB, ref_id=comment.id, org_id=bid.org_id, status="pending"))
    db.flush()
    _audit(db, user, "comment_analysis", comment)
    if data.later:
        bid_lots.follow_comment(bid, comment, analysis.data)
        db.commit()
        return comment
    credits.charge(
        db,
        db.get_one(Organization, bid.org_id),
        ACTION,
        user_id=user.id,
        bid_id=bid.id,
        ref_id=comment.id,
    )
    db.commit()
    try:
        queue.enqueue_review_point(comment.id)
    except Exception:
        logger.exception("could not enqueue the review %s", comment.id)
        _fail(db, comment, QUEUE_DOWN)
    return comment


def can_validate(comment: AnalysisComment, analysis: DceAnalysis) -> bool:
    """A comment on one point that nobody read yet, its point still in this analysis."""
    if comment.point == points.ALL or analysis.data is None or not waiting(comment, analysis):
        return False
    if comment.point == "requirements" and comment.dce_analysis_id != analysis.id:
        return False  # numbered again since
    try:
        points.label_of(analysis.data, comment.point, comment.item)
    except KeyError:
        return False
    return True


def validate(
    db: Session, user: User, bid: Bid, comment_id: uuid.UUID, queue: JobQueue
) -> AnalysisComment:
    """« Valider » a note: its point is read again now, like a comment sent at once (ADR-077)."""
    credits.lock_org(db, bid.org_id)
    comment = _comment(db, bid, comment_id)
    analysis = _ready(db, bid)
    if comment.point == points.ALL:
        raise ApiError(409, "whole_analysis", WHOLE)
    if comment.status == "reading":
        raise ApiError(409, "point_reading", READING)
    if not waiting(comment, analysis):
        raise ApiError(409, "nothing_to_validate", SETTLED)
    if not can_validate(comment, analysis):
        raise ApiError(409, "point_gone", GONE)
    data = AnalysisCommentIn(point=comment.point, item=comment.item, text=comment.text)
    return ask(db, user, bid, data, queue, instead=comment)


def close_stale(db: Session, comment: AnalysisComment) -> None:
    """A review left for dead: failed, its credit given back (caller commits)."""
    comment.status, comment.error = "error", INTERRUPTED
    set_job_status(db, JOB, comment.id, "error", INTERRUPTED)
    _tell(db, comment)


_ENDS = {
    "fixed": "Le point est corrigé dans l'analyse.",
    "company": "L'analyse suit votre version.",
    "kept": "Le DCE dit autre chose, rien n'est changé : dites « garde ma version » pour l'imposer.",
    "answered": "Il n'y avait rien à corriger.",
}


def _tell(db: Session, comment: AnalysisComment) -> None:
    """How the review ended, in the conversation that asked for it (ADR-077)."""
    label = f"« {points.bare_label(comment.label)} »"
    if comment.status == "error":
        text = f"{label} : la relecture n'a pas abouti, le crédit est rendu. {comment.error}"
    else:
        end = "Le point est mis de côté." if comment.set_aside and comment.change else None
        text = f"{label} : {comment.answer or ''}{where(comment.source)} "
        text += end or _ENDS.get(comment.verdict or "", "")
    follow.tell(db, comment.id, " ".join(text.split()))


def _fail(db: Session, comment: AnalysisComment, message: str) -> None:
    comment.status, comment.error = "error", message
    set_job_status(db, JOB, comment.id, "error", message)  # gives the credit back
    _tell(db, comment)
    db.commit()


# ---------- the review ---------------------------------------------------------------------


def run_review_point(db: Session, comment_id: uuid.UUID) -> None:
    comment = db.get(AnalysisComment, comment_id)
    if comment is None or comment.status != "reading":
        return
    scope_session(db, comment.org_id)
    set_job_status(db, JOB, comment.id, "running")
    comment.updated_at = datetime.now(UTC)
    db.commit()
    try:
        _review(db, comment)
    except llm.LlmProviderError:
        db.rollback()
        _fail(db, comment, PROVIDER_DOWN)
    except llm.LlmInvalidOutput:
        db.rollback()
        _fail(db, comment, FAILED)
    except llm.LlmError as exc:  # not configured, budget spent: said as it is
        db.rollback()
        _fail(db, comment, str(exc))
    except Exception:
        logger.exception("review %s failed", comment_id)
        db.rollback()
        _fail(db, comment, FAILED)


def _review(db: Session, comment: AnalysisComment) -> None:
    bid = db.get_one(Bid, comment.bid_id)
    analysis = _latest(db, bid)
    if analysis is None or analysis.id != comment.dce_analysis_id or analysis.data is None:
        _fail(db, comment, REDONE)
        return
    try:
        current = points.read(analysis.data, comment.point, comment.item)
    except KeyError:
        _fail(db, comment, GONE)
        return
    docs, _ = analysis_svc.load_docs(db, db.get_one(DceVersion, analysis.dce_version_id))
    cited = _sources(current)
    picked, cut = pick_pages(
        docs, cited, points.words_of(comment.point, comment.text, current), MAX_CHARS
    )
    whole_list = comment.point == "required_documents" and comment.item is None
    shape = SHAPES.get(comment.point, _TEXT)
    prompt = load_prompt(PROMPT)
    system, user_msg = prompt.render(
        company=tagless(analysis_svc.company_summary(db, db.get_one(Organization, comment.org_id))),
        market=tagless(_market(analysis.data)),
        previous=said(db, bid.id, without=comment.id).text,
        label=tagless(comment.label),
        point=(
            tagless(json.dumps(bare(current), ensure_ascii=False))
            if current is not None
            else "(rien dans la fiche)"
        ),
        comment=tagless(comment.text),
        task=(
            TASK_FORGOTTEN
            if comment.point == "watch_points" and comment.item is None
            else TASK_POINT
        ),
        shape=f"[{shape}]" if whole_list else shape,
        coverage=(
            "Le DCE est long : seules les pages les plus proches du point te sont données."
            " `silent` veut dire « pas dans les pages lues » : dis-le dans `answer`."
            if cut
            else "Toutes les pages lisibles du DCE te sont données."
        ),
        documents="\n\n".join(analysis_svc.render(doc, pages) for doc, pages in picked),
    )
    result = llm.complete(
        db,
        org_id=comment.org_id,
        task=TASK,
        messages=[{"role": "system", "content": system}, {"role": "user", "content": user_msg}],
        response_model=PointReview,
        prompt_version=prompt.version,
        bid_id=bid.id,
        max_tokens=MAX_OUTPUT_TOKENS,
    )
    sent = {(doc.name, page) for doc, pages in picked for page, _ in pages} | cited
    _settle(db, bid, comment, result.data, current, docs, sent)


def _settle(
    db: Session,
    bid: Bid,
    comment: AnalysisComment,
    review: PointReview,
    current: Any,
    docs: list[Doc],
    sent: set[tuple[str, int]],
) -> None:
    """What the review changes, checked by the server: a page the model did not receive proves
    nothing, and the DCE is never said to agree without one."""
    source = analysis_svc.Sources(docs, sent).resolve(review.source)
    verdict, answer = review.verdict, review.answer.strip()[:1000]
    aside = review.set_aside and (
        comment.item is not None or comment.point == "site_visit"
    )  # a whole list is never thrown away
    if verdict in ("confirmed", "contradicted") and source is None:
        answer = NO_PAGE if verdict == "confirmed" else NO_OTHER_PAGE
        verdict = "silent"
    value = None if aside else _checked(comment, review.value, docs, sent, source, verdict)
    if value is not None and verdict != "confirmed":
        value = _on_word(value, current)
    if verdict != "answer_only" and not aside and value is None:
        verdict = "answer_only"  # nothing usable to put in the sheet: the answer stays
    comment.answer, comment.source, comment.follow_up = answer, source, None
    comment.wider = review.wider and verdict != "answer_only"
    forgotten = comment.point == "watch_points" and comment.item is None

    analysis = _latest(db, bid, lock=True)  # another point may have been corrected meanwhile
    if analysis is None or analysis.id != comment.dce_analysis_id:
        _fail(db, comment, REDONE)
        return
    comment.status, comment.error = "done", None
    if verdict == "answer_only":
        comment.verdict = "answered"
    elif verdict == "contradicted" or (verdict == "silent" and forgotten):
        comment.verdict = "kept"
        comment.set_aside, comment.proposed = aside, value
    else:
        comment.verdict = "fixed" if verdict == "confirmed" else "company"
        comment.set_aside = aside
        try:
            _put(db, bid, analysis, comment, value)
        except KeyError:  # set aside by another comment during the reading
            _fail(db, comment, GONE)
            return
    set_job_status(db, JOB, comment.id, "done")
    _tell(db, comment)
    logger.info("point %s of %s read again: %s", comment.point, bid.id, comment.verdict)
    db.commit()


def _checked(
    comment: AnalysisComment,
    value: Any,
    docs: list[Doc],
    sent: set[tuple[str, int]],
    source: dict[str, Any] | None,
    verdict: str,
) -> Any:
    """The model's value through the analysis' own schema and source check; None if unusable."""
    if value is None or verdict == "answer_only":
        return None
    sources = analysis_svc.Sources(docs, sent)

    def cite(node: Any) -> None:
        """The review's page for what the model left without a valid one."""
        if isinstance(node, list):
            for row in node:
                cite(row)
        elif isinstance(node, dict):
            given = node.get("source")
            known = isinstance(given, dict) and isinstance(given.get("file"), str)
            if not known or sources.resolve(Source.model_validate(given)) is None:
                node["source"] = bare(source)

    raw = json.loads(json.dumps(value))  # our own copy
    if verdict == "confirmed":  # the page found proves the point
        for part in raw.values() if comment.point == "amount" and isinstance(raw, dict) else [raw]:
            cite(part)
    try:
        parsed = DceAnalysisData.model_validate(points.wrap(comment.point, comment.item, raw))
    except ValueError:
        return None
    checked, _ = analysis_svc.verify(parsed, docs, sent, on_word=verdict != "confirmed")
    out = points.unwrap(checked, comment.point, comment.item)
    if comment.point == "amount" and not any((out or {}).values()):
        return None
    if comment.point == "requirements" and out is not None:
        out["ref"] = comment.item  # its number never changes
    return out or None


def _on_word(value: Any, current: Any) -> Any:
    """The company's own version: what changed cites no page of the DCE, none says it."""
    if value == current:
        return value
    if isinstance(value, list):
        rows = current if isinstance(current, list) else []
        return [row if row in rows else _on_word(row, None) for row in value]
    if not isinstance(value, dict):
        return value
    if "source" in value:
        return {**value, "source": None}
    parts = current if isinstance(current, dict) else {}
    return {key: _on_word(part, parts.get(key)) for key, part in value.items()}


# ---------- in the sheet, and out of it ----------------------------------------------------


def _put(
    db: Session, bid: Bid, analysis: DceAnalysis, comment: AnalysisComment, value: Any
) -> None:
    assert analysis.data is not None
    new, change = points.apply(analysis.data, comment.point, comment.item, value)
    comment.change, comment.proposed = change, None
    comment.dce_analysis_id = analysis.id
    _save(db, bid, analysis, new, comment)


def _save(
    db: Session,
    bid: Bid,
    analysis: DceAnalysis,
    new: dict[str, Any],
    comment: AnalysisComment,
    undone: bool = False,
) -> None:
    """The sheet corrected, and the dossier with it (ADR-075)."""
    old = analysis.data or {}
    analysis.data = new
    if undone:
        bid_facts.forget_comment(bid, comment, old, new)
    else:
        bid_facts.follow_comment(bid, comment, new)
    if comment.point == "requirements":
        _sync_requirements(db, analysis)
    org = db.get_one(Organization, analysis.org_id)
    opinion = analysis_svc.review(db, org, bid, new)[1]
    analysis.go_no_go_score = opinion.score if opinion else None


def _sync_requirements(db: Session, analysis: DceAnalysis) -> None:
    """The table that the memoir reads follows the sheet; a number is never given again."""
    rows = {
        r.ref: r
        for r in db.scalars(select(Requirement).where(Requirement.dce_analysis_id == analysis.id))
    }
    for position, req in enumerate((analysis.data or {}).get("requirements") or []):
        row = rows.pop(req["ref"], None)
        if row is None:
            row = Requirement(
                org_id=analysis.org_id,
                bid_id=analysis.bid_id,
                dce_analysis_id=analysis.id,
                ref=req["ref"],
            )
            db.add(row)
        source = req.get("source") or {}
        row.position, row.text = position, req["text"]
        row.category, row.importance = req["category"], req["importance"]
        row.source_file_id = uuid.UUID(source["dce_file_id"]) if source.get("dce_file_id") else None
        row.page = source.get("page")
    if not rows:
        return
    for section in db.scalars(  # the chapters planned for it: the plan could not be saved
        select(MemoirSection)
        .join(Memoir, Memoir.id == MemoirSection.memoir_id)
        .where(Memoir.dce_analysis_id == analysis.id)
    ):
        section.requirement_refs = [ref for ref in section.requirement_refs if ref not in rows]
    for gone in rows.values():
        db.delete(gone)


def waiting(comment: AnalysisComment, analysis: DceAnalysis) -> bool:
    """Said since this analysis, and not in it yet (a note, or a review that failed)."""
    noted = comment.verdict == "noted" and comment.created_at > analysis.created_at
    return comment.status == "error" or (noted and comment.follow_up is None)


def shown_item(comment: AnalysisComment, analysis_id: uuid.UUID) -> str | None:
    """The item the comment is shown under, by its text of today; None once it left the sheet,
    or when the requirements were numbered again by a later analysis."""
    if comment.point == "requirements" and comment.dce_analysis_id != analysis_id:
        return None
    key = points.POINTS[comment.point].item_key if comment.point in points.POINTS else None
    if key is None or comment.change is None or comment.change["place"] is None:
        return comment.item
    after = comment.change["after"]
    return after.get(key) if isinstance(after, dict) else None


def _comment(db: Session, bid: Bid, comment_id: uuid.UUID) -> AnalysisComment:
    comment = db.get(AnalysisComment, comment_id, populate_existing=True)
    if comment is None or comment.bid_id != bid.id:
        raise ApiError(404, "not_found", "Commentaire introuvable.")
    return comment


def keep(db: Session, user: User, bid: Bid, comment_id: uuid.UUID) -> None:
    """« Garder ma version »: the DCE says otherwise, the company decides."""
    credits.lock_org(db, bid.org_id)
    comment = _comment(db, bid, comment_id)
    if comment.verdict != "kept":
        raise ApiError(409, "nothing_to_keep", "Il n'y a pas d'autre version à garder.")
    analysis = _ready(db, bid, lock=True)
    if analysis.id != comment.dce_analysis_id:
        raise ApiError(
            409, "analysis_redone", "L'analyse a été refaite : commentez le point de nouveau."
        )
    try:
        _put(db, bid, analysis, comment, comment.proposed)
    except KeyError:
        raise ApiError(409, "point_gone", GONE) from None
    comment.verdict, comment.follow_up = "company", None
    comment.confirmed_at = datetime.now(UTC)  # it has seen what the DCE of today says
    _audit(db, user, "keep_comment", comment)
    db.commit()


def remove(db: Session, user: User, bid: Bid, comment_id: uuid.UUID) -> None:
    """« Annuler »: the point as before, and the comment forgotten."""
    credits.lock_org(db, bid.org_id)
    comment = _comment(db, bid, comment_id)
    if comment.status == "reading":
        raise ApiError(409, "point_reading", READING)
    analysis = _latest(db, bid, lock=True)
    if (
        comment.change is not None
        and analysis is not None
        and analysis.id == comment.dce_analysis_id
        and analysis.data is not None
    ):
        try:
            back = points.undo(analysis.data, comment.point, comment.change)
        except points.Moved:
            raise ApiError(409, "changed_since", CHANGED_SINCE) from None
        _save(db, bid, analysis, back, comment, undone=True)
    _audit(db, user, "remove_comment", comment)
    db.delete(comment)
    db.commit()
