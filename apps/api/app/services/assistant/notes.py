"""« Retiens que… » (ADR-087): what a person wants known at each of their questions. Given to the
model as data, never as an order; never a password."""

import re
import uuid

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.errors import ApiError
from app.db.models import AssistantNote, User
from app.domain.assistant import holds_words, said_words
from app.domain.crm import normalize_name
from app.schemas.assistant import NoteOut, ToolOut
from app.services.assistant import arguments as arg
from app.services.assistant import journal
from app.services.assistant.asker import Asker
from app.services.assistant.records import ask_for, refused
from app.services.company_word import tagless

MOST = 50
_SECRET = re.compile(
    r"mots? de passe|password|code (?:secret|pin|confidentiel)|carte (?:bancaire|bleue)|cryptogramme",
    re.IGNORECASE,
)


def all_of(db: Session, user: User) -> list[AssistantNote]:
    query = select(AssistantNote).where(AssistantNote.user_id == user.id)
    found = db.scalars(query.order_by(AssistantNote.created_at, AssistantNote.id))
    return [n for n in found if journal.readable(user, n.text)]


def listed(db: Session, user: User) -> list[NoteOut]:
    return [NoteOut(id=n.id, text=n.text) for n in all_of(db, user)]


def remove(db: Session, user: User, note_id: uuid.UUID) -> None:
    note = db.get(AssistantNote, note_id)
    if note is None or note.user_id != user.id:
        raise ApiError(404, "not_found", "Cette note n'existe plus.")
    db.delete(note)
    db.commit()


def told(db: Session, user: User) -> str:
    """For the question: what the person asked to be known."""
    return "\n".join(f"- {tagless(n.text)}" for n in all_of(db, user)) or "(rien)"


def _forgotten(ask: Asker, words: str) -> ToolOut:
    kept = all_of(ask.db, ask.user)
    wanted = said_words(words)
    found = [n for n in kept if holds_words(wanted, [n.text])]
    if not found:  # not side by side: every word, wherever it is
        each = wanted.split()
        found = [n for n in kept if all(w in normalize_name(n.text).split() for w in each)]
    if not found:
        return refused("Je ne retiens rien de tel.", ce_que_je_retiens=[n.text for n in kept])
    if len(found) > 1:
        return ask_for("Que faut-il oublier ?", choix=[n.text for n in found])
    text = found[0].text
    remove(ask.db, ask.user, found[0].id)
    return ToolOut(ok=True, facts={"fait": f"C'est oublié : « {text} »"})


def remember(ask: Asker, args: arg.Memory) -> ToolOut:
    if args.forget:
        return _forgotten(ask, args.forget)
    text = " ".join((args.text or "").split())
    if not text:
        return ask_for("Que faut-il retenir ?")
    if _SECRET.search(text):
        return refused("Je ne garde ni mot de passe, ni code secret, ni carte bancaire.")
    kept = all_of(ask.db, ask.user)
    if any(normalize_name(n.text) == normalize_name(text) for n in kept):
        return ToolOut(ok=True, facts={"fait": f"Je le savais déjà : « {text} »"})
    count = ask.db.scalar(
        select(func.count()).select_from(AssistantNote).where(AssistantNote.user_id == ask.user.id)
    )
    if (count or 0) >= MOST:
        return refused(f"Je retiens déjà {MOST} choses : il faut d'abord en oublier une.")
    ask.db.add(AssistantNote(org_id=ask.org.id, user_id=ask.user.id, text=text))
    ask.db.commit()
    return ToolOut(ok=True, facts={"fait": f"C'est retenu : « {text} »"})
