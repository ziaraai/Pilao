"""What the assistant changed (ADR-083), kept in the company's journal as it was before and as it
is after: to undo it, and never to do the same order twice when only the model repeats it."""

import uuid
from typing import Any

from pydantic import BaseModel, ValidationError
from sqlalchemy import select

from app.db.models import AssistantEntry, AuditLog
from app.services.assistant.asker import Asker

NOT_UNDONE = (
    "Il n'y a rien à annuler : il a été changé à l'écran depuis, ou jamais par l'assistant."
)
DONE_ALREADY = "C'est déjà fait."
_LOOKED = 12  # the last entries of the conversation


def keep(
    ask: Asker,
    action: str,
    entity: str,
    entity_id: uuid.UUID,
    before: dict[str, Any],
    after: dict[str, Any],
) -> None:
    if before == after:
        return
    ask.db.add(
        AuditLog(
            org_id=ask.org.id,
            user_id=ask.user.id,
            action=action,
            entity=entity,
            entity_id=entity_id,
            meta={"before": before, "after": after},
        )
    )
    ask.db.commit()


def before_last(
    ask: Asker, action: str, entity_id: uuid.UUID, now: dict[str, Any]
) -> dict[str, Any] | None:
    """What it was before the assistant's last change that is still in place; None: changed
    since on a screen, or never by the assistant."""
    logs = ask.db.scalars(
        select(AuditLog)
        .where(AuditLog.entity_id == entity_id, AuditLog.action == action)
        .order_by(AuditLog.at.desc(), AuditLog.id)
    )
    return next((dict(x.meta["before"]) for x in logs if x.meta["after"] == now), None)


def repeated(ask: Asker, tool: str, args: BaseModel) -> bool:
    """The same order, just done, given again by the model: the person said nothing since."""
    if ask.talk is None:
        return False
    entries = ask.db.scalars(
        select(AssistantEntry)
        .where(AssistantEntry.conversation_id == ask.talk.id)
        .order_by(AssistantEntry.seq.desc())
        .limit(_LOOKED)
    )
    for e in entries:
        if e.kind == "user":
            return False
        if e.tool == tool and e.ok:
            try:
                same = type(args).model_validate(e.args or {}) == args
            except ValidationError:
                same = False
            if same:
                return True
    return False
