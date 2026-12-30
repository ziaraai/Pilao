"""Chapter editing and history (US-4.4, P2-05).

Every text a chapter receives (drafted by the model, edited by the user, restored from the
history) becomes a numbered revision. An edit names the revision it started from: if the
chapter changed meanwhile (regeneration, a colleague's edit), it is refused rather than
silently overwriting the newer text.
"""

import uuid
from collections.abc import Sequence
from typing import Any

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.core.errors import ApiError
from app.db.models import (
    AuditLog,
    Memoir,
    MemoirComment,
    MemoirSection,
    MemoirSectionRevision,
    User,
)
from app.domain.memoir_checks import flag_dicts, flags_after_edit, force_title, same_doubt

MAX_CHAPTER_CHARS = 60_000
CHECKED = ("number", "name")  # found nowhere in what the company gave
CONFLICT = (
    "Ce chapitre a changé depuis que vous l'avez ouvert (nouvelle rédaction ou autre "
    "modification). Votre texte n'a pas été enregistré : copiez-le, puis rechargez."
)
MOVED = "Ce chapitre vient de changer : relisez-le."


def add_revision(
    db: Session,
    section: MemoirSection,
    origin: str,
    user_id: uuid.UUID | None,
    instruction: str | None = None,
    model: str | None = None,
    prompt_version: str | None = None,
) -> MemoirSectionRevision:
    """Record the section's current text as its next revision (the caller holds its lock)."""
    section.revision += 1
    revision = MemoirSectionRevision(
        org_id=section.org_id,
        section_id=section.id,
        revision=section.revision,
        origin=origin,
        content_md=section.content_md or "",
        flags=section.flags,
        sources=section.sources,
        covered_refs=section.covered_refs,
        instruction=instruction,
        # a sentence completed (ADR-048) names its own model, the chapter keeps its own
        model=model or (section.generated_by_model if origin == "generated" else None),
        prompt_version=prompt_version
        or (section.prompt_version if origin == "generated" else None),
        created_by=user_id,
    )
    db.add(revision)
    return revision


def mark_review_stale(memoir: Memoir) -> None:
    if memoir.review_status in ("ready", "error"):
        memoir.review_status = "stale"


def mark_matrix_stale(memoir: Memoir) -> None:
    """The text changed after the checks: they are kept, flagged as outdated."""
    if memoir.conformity_status in ("ready", "error"):
        memoir.conformity_status = "stale"
    mark_review_stale(memoir)


def _locked(db: Session, section: MemoirSection) -> tuple[Memoir, MemoirSection]:
    locked = db.get_one(MemoirSection, section.id, populate_existing=True, with_for_update=True)
    memoir = db.get_one(Memoir, locked.memoir_id)
    if memoir.status == "draft":
        raise ApiError(409, "memoir_not_generated", "Lancez d'abord la rédaction du mémoire.")
    if locked.status in ("pending", "generating"):
        raise ApiError(409, "section_busy", "Ce chapitre est en cours de rédaction.")
    return memoir, locked


def _editable(
    db: Session, section: MemoirSection, base_revision: int, conflict: str = CONFLICT
) -> tuple[Memoir, MemoirSection]:
    memoir, locked = _locked(db, section)
    if locked.revision != base_revision:
        raise ApiError(409, "edit_conflict", conflict)
    return memoir, locked


def settle_changes(db: Session, section: MemoirSection) -> None:
    """The chapter was read, or is drafted again: what changed in it is no longer to keep or not."""
    db.execute(
        update(MemoirComment)
        .where(
            MemoirComment.section_id == section.id,
            MemoirComment.outcome == "changed",
            MemoirComment.kept.is_(False),
        )
        .values(kept=True)
        .execution_options(synchronize_session="fetch")
    )


def mark_read(db: Session, user: User, section: MemoirSection, revision: int) -> MemoirSection:
    """« C'est bon » (ADR-106): this very text has been read by the company."""
    _, locked = _editable(db, section, revision, MOVED)
    if not locked.revision:
        raise ApiError(409, "memoir_not_generated", "Ce chapitre n'est pas encore rédigé.")
    locked.read_revision = locked.revision
    settle_changes(db, locked)
    db.add(
        AuditLog(
            user_id=user.id,
            action="read_chapter",
            entity="memoir_section",
            entity_id=locked.id,
            meta={"revision": locked.revision},
        )
    )
    db.commit()
    return locked


def confirm_terms(
    db: Session, user: User, section: MemoirSection, terms: Sequence[str]
) -> MemoirSection:
    """« C'est juste » (ADR-106): the company says so, it is no longer to check, whichever of
    the versions comes back, nor in the other chapters that say the same. A new draft is
    checked again."""
    memoir, locked = _locked(db, section)
    right = [f for f in locked.flags if f.get("type") in CHECKED and f.get("term") in terms]

    def left(flags: list[dict[str, Any]]) -> list[dict[str, Any]]:
        return [f for f in flags if not any(same_doubt(f, r) for r in right)]

    others = db.scalars(
        select(MemoirSection)
        .where(MemoirSection.memoir_id == memoir.id, MemoirSection.id != locked.id)
        .with_for_update(skip_locked=True)
        .execution_options(populate_existing=True)
    ).all()
    settled = [locked, *(s for s in others if s.status not in ("pending", "generating"))]
    for chapter in settled:
        chapter.flags = left(chapter.flags)
    versions = select(MemoirSectionRevision).where(
        MemoirSectionRevision.section_id.in_([s.id for s in settled])
    )
    for version in db.scalars(versions):
        version.flags = left(version.flags)
    db.add(
        AuditLog(
            user_id=user.id,
            action="confirm_terms",
            entity="memoir_section",
            entity_id=locked.id,
            meta={"terms": list(terms)},
        )
    )
    db.commit()
    return locked


def edit_section(
    db: Session, user: User, section: MemoirSection, body_md: str, base_revision: int
) -> MemoirSection:
    """US-4.4 CA1. The planned title is kept: the user edits the body of the chapter."""
    body = body_md.strip()
    if not body:
        raise ApiError(422, "empty_chapter", "Le chapitre ne peut pas être vide.")
    if len(body) > MAX_CHAPTER_CHARS:
        raise ApiError(422, "chapter_too_long", "Chapitre trop long (60 000 caractères maximum).")
    memoir, locked = _editable(db, section, base_revision)
    locked.content_md = force_title(body, locked.title)
    locked.flags = flag_dicts(flags_after_edit(locked.content_md, locked.flags, locked.word_budget))
    locked.status, locked.error, locked.edited_by_user = "ready", None, True
    add_revision(db, locked, "edited", user.id)
    mark_matrix_stale(memoir)
    db.add(
        AuditLog(
            user_id=user.id,
            action="edit",
            entity="memoir_section",
            entity_id=locked.id,
            meta={"revision": locked.revision},
        )
    )
    db.commit()
    return locked


def restore_revision(
    db: Session, user: User, section: MemoirSection, revision_id: uuid.UUID, base_revision: int
) -> MemoirSection:
    old = db.scalar(
        select(MemoirSectionRevision).where(
            MemoirSectionRevision.id == revision_id,
            MemoirSectionRevision.section_id == section.id,
        )
    )
    if old is None:
        raise ApiError(404, "not_found", "Version introuvable.")
    memoir, locked = _editable(db, section, base_revision)
    locked.content_md, locked.flags = old.content_md, old.flags
    locked.sources, locked.covered_refs = old.sources, old.covered_refs
    locked.status, locked.error = "ready", None
    locked.edited_by_user = old.origin != "generated"
    add_revision(db, locked, "restored", user.id)
    mark_matrix_stale(memoir)
    db.add(
        AuditLog(
            user_id=user.id,
            action="restore",
            entity="memoir_section",
            entity_id=locked.id,
            meta={"from_revision": old.revision, "revision": locked.revision},
        )
    )
    db.commit()
    return locked
