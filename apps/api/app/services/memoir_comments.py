"""Comments on the memoir (ADR-078).

The company touches a passage and says what to change, or fills what is missing there; the AI
changes that passage and nothing else (in the background), the server puts it in its place. A
comment about the whole chapter changes the passages it speaks of. A figure or a name that is
neither in the company's data nor in its words is flagged « à vérifier », as in the drafting.
Each change is a version of the chapter, and is taken back in one click.
"""

import json
import logging
import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ai import llm
from app.ai.prompts import load_prompt
from app.core.errors import ApiError
from app.core.tenancy import scope_session
from app.db.models import (
    AuditLog,
    Bid,
    Job,
    Memoir,
    MemoirComment,
    MemoirSection,
    MemoirSectionRevision,
    Organization,
    User,
)
from app.domain.memoir_checks import (
    Flag,
    check_chapter,
    flag_dicts,
    flags_after_edit,
    force_title,
)
from app.domain.passages import Edit, Passage, Piece, locate, passages, revert, rewrite
from app.schemas.drafting import MemoirChangeOut
from app.services import company_word, credits
from app.services.assistant import follow
from app.services.jobs import set_job_status
from app.services.memoir_drafting import (
    chapter_market,
    company_data_for_bid,
    tag_safe,
    tender_text,
)
from app.services.memoir_editing import add_revision, mark_matrix_stale
from app.workers.queue import JobQueue

logger = logging.getLogger("pilao.memoir_comments")

JOB = "change_passage"
ACTION = TASK = "passage_change"
PROMPT = "correction_memoire"
STALE_AFTER = timedelta(minutes=15)  # past the queue's timeout (600 s): the change is dead
MAX_OUTPUT_TOKENS = 6_000

QUEUE_DOWN = "File d'attente indisponible : envoyez votre commentaire de nouveau."
PROVIDER_DOWN = "Service d'IA indisponible : envoyez votre commentaire de nouveau."
FAILED = "La correction n'a pas abouti : envoyez votre commentaire de nouveau."
INTERRUPTED = "La correction a été interrompue : envoyez votre commentaire de nouveau."
MOVED = "Ce passage a changé entre-temps : relisez-le, puis commentez-le de nouveau."
NOT_DRAFTED = "Lancez d'abord la rédaction du mémoire."
BUSY = "Ce chapitre est en cours de rédaction : attendez sa fin."
WORKING = "Ce passage est déjà en cours de correction : attendez sa fin."
NOTHING = "Rien n'a été changé : dites ce que vous voulez lire à la place."
NO_WAY_BACK = (
    "Le chapitre a encore changé depuis : reprenez la version voulue dans son « Historique »."
)
_ONE = "Ne change que le passage {n} : les autres sont donnés pour comprendre."
_ALL = "Change seulement les passages concernés, le moins possible. Le passage 1 est le titre \
imposé : ne le change pas."


def comments_of(db: Session, section_ids: list[uuid.UUID]) -> list[MemoirComment]:
    return list(
        db.scalars(
            select(MemoirComment)
            .where(MemoirComment.section_id.in_(section_ids))
            .order_by(MemoirComment.created_at, MemoirComment.id)
        )
    )


def _ready(memoir: Memoir, section: MemoirSection) -> str:
    if section.status in ("pending", "generating") and memoir.status != "draft":
        raise ApiError(409, "section_busy", BUSY)
    if memoir.status == "draft" or not section.content_md:
        raise ApiError(409, "memoir_not_generated", NOT_DRAFTED)
    return section.content_md


def start_change(
    db: Session,
    user: User,
    section: MemoirSection,
    text: str,
    passage: str | None,
    place: int | None,
    queue: JobQueue,
    document: dict[str, str] | None = None,
) -> MemoirComment:
    """Ask for the change (in the background). ``passage``: the words of the one touched;
    ``document``: the file given for it, its name and its text."""
    credits.lock_org(db, section.org_id)  # a second click waits here, then finds the first one
    db.refresh(section)
    memoir = db.get_one(Memoir, section.memoir_id, populate_existing=True)
    found = passages(_ready(memoir, section))
    if passage is not None:
        at = locate(found, passage, -1 if place is None else place)
        if at is None:
            raise ApiError(409, "passage_changed", MOVED)
        place = at
        if found[at].shape == "title":  # the planned title stays: it speaks of the chapter
            passage = place = None
    for other in comments_of(db, [section.id]):
        if other.status == "working" and (other.passage, other.place) == (passage, place):
            if other.updated_at >= datetime.now(UTC) - STALE_AFTER:
                raise ApiError(409, "passage_busy", WORKING)
            close_stale(db, other)
    comment = MemoirComment(
        org_id=section.org_id,
        bid_id=memoir.bid_id,
        section_id=section.id,
        chapter=section.title,
        passage=passage,
        place=place,
        text=text,
        document=document,
        status="working",
        created_by=user.id,
    )
    db.add(comment)
    db.flush()
    db.add(Job(kind=JOB, ref_id=comment.id, org_id=section.org_id, status="pending"))
    db.add(
        AuditLog(
            user_id=user.id,
            action="comment",
            entity="memoir_section",
            entity_id=section.id,
            meta={"passage": place, "chapter": section.title},
        )
    )
    credits.charge(
        db,
        db.get_one(Organization, section.org_id),
        ACTION,
        user_id=user.id,
        bid_id=memoir.bid_id,
        ref_id=comment.id,
    )
    db.commit()
    try:
        queue.enqueue_change_passage(comment.id)
    except Exception:
        logger.exception("could not enqueue the change %s", comment.id)
        _fail(db, comment, QUEUE_DOWN)
    return comment


def close_stale(db: Session, comment: MemoirComment) -> None:
    """A change left for dead: failed, its credits given back (caller commits)."""
    comment.status, comment.error = "error", INTERRUPTED
    set_job_status(db, JOB, comment.id, "error", INTERRUPTED)


def _fail(db: Session, comment: MemoirComment, message: str) -> None:
    comment.status, comment.error = "error", message
    set_job_status(db, JOB, comment.id, "error", message)  # gives the credits back
    follow.tell(db, comment.id, f"« {comment.chapter} » : {message}")
    db.commit()


def _edits(out: MemoirChangeOut, found: list[Passage], target: int | None) -> list[Edit]:
    """The model's changes, kept inside the passage the company touched."""
    return [
        Edit(found[c.passage - 1].text, c.passage - 1, c.action, c.text)
        for c in out.changes
        if 1 <= c.passage <= len(found) and target in (None, c.passage - 1)
    ]


def _flags(section: MemoirSection, pieces: list[Piece], context: str, tender: str) -> list[Flag]:
    """The flags of the chapter as it is now, and what the new words bring from nowhere."""
    kept = flags_after_edit(section.content_md or "", section.flags, section.word_budget)
    known = {f.term for f in kept}
    new = check_chapter("\n\n".join(p.after for p in pieces), context, [], 0, tender)
    return kept + [f for f in new if f.type in ("number", "name") and f.term not in known]


def run_change_passage(db: Session, comment_id: uuid.UUID) -> None:
    comment = db.get(MemoirComment, comment_id)
    if comment is None or comment.status != "working":
        return
    scope_session(db, comment.org_id)
    set_job_status(db, JOB, comment.id, "running")
    db.commit()
    try:
        _change(db, comment)
    except llm.LlmProviderError:
        db.rollback()
        _fail(db, db.get_one(MemoirComment, comment_id), PROVIDER_DOWN)
    except llm.LlmError as exc:
        db.rollback()
        _fail(db, db.get_one(MemoirComment, comment_id), str(exc))
    except Exception:
        logger.exception("the change %s failed", comment_id)
        db.rollback()
        _fail(db, db.get_one(MemoirComment, comment_id), FAILED)


def _change(db: Session, comment: MemoirComment) -> None:
    section = db.get(MemoirSection, comment.section_id) if comment.section_id else None
    if section is None:
        return _fail(db, comment, MOVED)
    memoir = db.get_one(Memoir, section.memoir_id)
    bid = db.get_one(Bid, memoir.bid_id)
    content = section.content_md or ""
    found = passages(content)
    target = None
    if comment.passage is not None:
        target = locate(found, comment.passage, -1 if comment.place is None else comment.place)
        if target is None:
            return _fail(db, comment, MOVED)
    org = db.get_one(Organization, comment.org_id)
    company = json.dumps(company_data_for_bid(db, org, bid), ensure_ascii=False, indent=1)
    market = chapter_market(db, memoir, section)
    before = company_word.said(db, bid.id).text
    prompt = load_prompt(PROMPT)
    system, user = prompt.render(
        scope=_ALL if target is None else _ONE.format(n=target + 1),
        tender_title=tag_safe(bid.title),
        section_title=tag_safe(section.title),
        passages="\n".join(
            f'<passage n="{n}">\n{tag_safe(p.text)}\n</passage>' for n, p in enumerate(found, 1)
        ),
        comment=tag_safe(comment.text),
        document=(
            tag_safe(f"{comment.document['name']}\n{comment.document['text']}")
            if comment.document
            else "(aucun)"
        ),
        market=market,
        company_comments=tag_safe(before),
        company_structured_json=company,
    )
    result = llm.complete(
        db,
        org_id=comment.org_id,
        task=TASK,
        bid_id=bid.id,
        prompt_version=prompt.version,
        messages=[{"role": "system", "content": system}, {"role": "user", "content": user}],
        response_model=MemoirChangeOut,
        max_tokens=MAX_OUTPUT_TOKENS,
    )
    edits = _edits(result.data, found, target)
    locked = db.get(MemoirSection, section.id, populate_existing=True, with_for_update=True)
    if locked is None or locked.status in ("pending", "generating"):
        return _fail(db, comment, BUSY)
    done = rewrite(locked.content_md or "", edits)
    if done is None:  # edited meanwhile: the company's own text wins
        return _fail(db, comment, MOVED)
    text, pieces = done
    answer = " ".join(result.data.answer.split())[:600]
    if pieces:
        locked.content_md = force_title(text, locked.title)
        given = comment.document["text"] if comment.document else ""
        context = f"{company}\n{market}\n{before}\n{bid.title}\n{content}\n{comment.text}\n{given}"
        locked.flags = flag_dicts(_flags(locked, pieces, context, tender_text(db, memoir)))
        locked.status, locked.error = "ready", None
        add_revision(
            db,
            locked,
            "generated",
            None,
            instruction=f"Commentaire : {comment.text}",
            model=result.model,
            prompt_version=prompt.version,
        )
        mark_matrix_stale(memoir)
        comment.outcome = "changed"
        comment.answer = answer or "C'est corrigé."
        comment.change = {
            "revision": locked.revision,
            "pieces": [{"before": p.before, "after": p.after} for p in pieces],
        }
    else:
        comment.outcome = "unchanged"
        # nothing changed though the model says so: never let it be believed
        comment.answer = NOTHING if result.data.changes or not answer else answer
    comment.status = "done"
    set_job_status(db, JOB, comment.id, "done")
    follow.tell(db, comment.id, f"« {locked.title} » : {comment.answer}")
    db.commit()


def keep_change(db: Session, user: User, comment: MemoirComment) -> MemoirComment:
    """« Garder » (ADR-106): the change is the text now; it can still be taken back."""
    if comment.change is None or comment.undone or comment.section_id is None:
        raise ApiError(409, "nothing_to_keep", "Il n'y a plus rien à garder ici.")
    comment.kept = True
    db.add(
        AuditLog(
            user_id=user.id,
            action="keep_comment",
            entity="memoir_section",
            entity_id=comment.section_id,
        )
    )
    db.commit()
    return comment


def undo_change(db: Session, user: User, comment: MemoirComment) -> MemoirSection:
    """« Annuler »: the passage as it was; what changed elsewhere since stays."""
    section = db.get(MemoirSection, comment.section_id) if comment.section_id else None
    if section is None or comment.change is None or comment.undone:
        raise ApiError(409, "nothing_to_undo", "Il n'y a plus rien à annuler ici.")
    locked = db.get_one(MemoirSection, section.id, populate_existing=True, with_for_update=True)
    memoir = db.get_one(Memoir, locked.memoir_id)
    content = _ready(memoir, locked)
    if locked.revision == comment.change["revision"]:
        old = db.scalars(
            select(MemoirSectionRevision).where(
                MemoirSectionRevision.section_id == locked.id,
                MemoirSectionRevision.revision == locked.revision - 1,
            )
        ).one()
        locked.content_md, locked.flags = old.content_md, old.flags
    else:
        text = revert(content, [Piece(**p) for p in comment.change["pieces"]])
        if text is None:
            raise ApiError(409, "no_way_back", NO_WAY_BACK)
        locked.content_md = force_title(text, locked.title)
        locked.flags = flag_dicts(
            flags_after_edit(locked.content_md, locked.flags, locked.word_budget)
        )
    comment.undone = True
    add_revision(db, locked, "restored", user.id, instruction=f"Annulé : {comment.text}")
    mark_matrix_stale(memoir)
    db.add(
        AuditLog(
            user_id=user.id, action="undo_comment", entity="memoir_section", entity_id=locked.id
        )
    )
    db.commit()
    return locked
