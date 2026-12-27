"""Which record the words name: one, or a question. Nothing is opened on a doubt."""

import re
import uuid
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from typing import Any

from sqlalchemy import select

from app.db.models import AssistantEntry
from app.domain.assistant import (
    close_enough,
    file_of,
    holds_words,
    kind_said,
    ref_in,
    ref_of,
    said_words,
    screen_of,
    signed_said,
    this_one,
    unsigned,
)
from app.domain.crm import matches, normalize_name
from app.domain.page_search import stems
from app.schemas.assistant import CardOut, ToolOut
from app.schemas.crm_search import SearchItemOut, SearchKind
from app.services.assistant.asker import Asker
from app.services.crm_search import by_kind
from app.services.files import record_of

SHOWN = 8  # records proposed at once: more would not be read, nor said
NEAR = 5
_NUMBER = re.compile(r"\b[A-Za-z]{1,10}-\d{4}-\d{1,6}\b")  # D-2026-0012, EG-2026-118
NAMES: dict[SearchKind, str] = {
    "client": "client",
    "contract": "contrat",
    "project": "chantier",
    "quote": "devis",
    "invoice": "facture",
    "order": "commande",
    "bid": "dossier",
    "agent": "agent",
    "product": "article",
    "supplier": "fournisseur",
}


@dataclass(frozen=True)
class Picked:
    one: SearchItemOut | None = None
    several: list[SearchItemOut] = field(default_factory=list)
    near: list[SearchItemOut] = field(default_factory=list)  # nothing matches: the close names


def refused(why: str, **more: Any) -> ToolOut:
    return ToolOut(ok=False, facts={"probleme": why, **more})


def ask_for(what: str | list[str], **more: Any) -> ToolOut:
    return ToolOut(ok=False, facts={"a_demander": what, **more})


def _all(ask: Asker, kinds: Sequence[SearchKind], words: str) -> list[SearchItemOut]:
    return [item for kind in kinds for item in by_kind(ask.db, kind, words)]


def _texts(item: SearchItemOut) -> list[str]:
    return [item.title, item.detail]


def on_screen(ask: Asker) -> tuple[str, str] | None:
    """The record of the screen: its page, or its PDF in the reader."""
    file_id = file_of(ask.page)
    if file_id is None:
        return screen_of(ask.page)
    owner = record_of(ask.db, file_id)
    return (owner[0], str(owner[1])) if owner else None


def looked_at(ask: Asker, kinds: Sequence[SearchKind]) -> SearchItemOut | None:
    """« ce dossier »: the record of the screen, else the only one of these kinds under the last
    answer that showed any (the CCTP just opened has left the screen of its dossier)."""
    seen = on_screen(ask)
    same = [k for k in kinds if seen is not None and k == seen[0]]
    if seen is not None and same:
        return next((i for i in _all(ask, same, "") if str(i.id) == seen[1]), None)
    if ask.talk is None:
        return None
    shown = ask.db.scalars(
        select(AssistantEntry.cards)
        .where(AssistantEntry.conversation_id == ask.talk.id, AssistantEntry.kind == "assistant")
        .order_by(AssistantEntry.seq.desc())
        .limit(NEAR)
    )
    for cards in shown:
        of_kind = {(c["kind"], c["id"]) for c in cards or [] if c["kind"] in kinds}
        if of_kind:
            kind, wanted = of_kind.pop()
            if of_kind:
                return None  # several: the person says which
            return next((i for i in _all(ask, [kind], "") if str(i.id) == wanted), None)
    return None


def pick(ask: Asker, said: str, kinds: Sequence[SearchKind]) -> Picked:
    """The record named by ``said`` among these kinds: its short reference, its number, its
    exact name, else the only one that holds every word."""
    ref = ref_in(said)
    if ref is not None:
        found = [i for i in _all(ask, kinds, "") if i.id.hex.startswith(ref)]
        return Picked(one=found[0]) if len(found) == 1 else Picked()
    heard = kind_said(said)
    if heard in kinds:  # « le devis Dupont »: only the quotes
        kinds = [k for k in kinds if k == heard]
    here = looked_at(ask, kinds) if this_one(said) else None
    if here is not None:
        return Picked(one=here)
    number = _NUMBER.search(said)
    words = normalize_name(number.group()) if number else said_words(said)
    if not words:
        return Picked()
    found = _all(ask, kinds, words)
    if number:
        found = [i for i in found if holds_words(words, _texts(i))]
        own = [i for i in found if holds_words(words, [i.detail])]
        found = own if len(own) == 1 else found  # « Avoir sur F-2026-0001 » only mentions it
    if len(found) > 1:
        same = [i for i in found if normalize_name(i.title) == words]
        whole = [i for i in found if holds_words(words, _texts(i))]
        found = same if len(same) == 1 else whole or found
    if len(found) == 1:
        return Picked(one=found[0])
    if found:
        return Picked(several=found)
    if number:
        return Picked()
    if signed_said(said) and unsigned(said):  # « le contrat signé de Dupont »: not its name
        return pick(ask, unsigned(said), kinds)
    return Picked(near=[i for i in _all(ask, kinds, "") if close_enough(words, _texts(i))][:NEAR])


def card(item: SearchItemOut, draft: bool = False) -> CardOut:
    return CardOut(**item.model_dump(), draft=draft)


def told(item: SearchItemOut) -> dict[str, str]:
    """A record in a few words, with the reference the model gives back to choose it."""
    return {"ref": ref_of(item.id), "quoi": item.title, "detail": item.detail}


def one_of(ask: Asker, what: str, kinds: Sequence[SearchKind]) -> SearchItemOut | ToolOut:
    """The record named, or the question to ask."""
    picked = pick(ask, what, [k for k in kinds if k in ask.kinds])
    return picked.one or doubt(what, picked)


def again(ask: Asker, kind: SearchKind, record_id: uuid.UUID) -> SearchItemOut | None:
    """The same record as it is now, after it was changed."""
    return next((i for i in by_kind(ask.db, kind, "") if i.id == record_id), None)


def choose[T](
    rows: Sequence[T], words: str | None, name: Callable[[T], str], question: str
) -> T | ToolOut:
    """What the words name on one record: an address, a contact, a chapter… The only one there
    when nothing is said; else the question, with the names."""
    found = list(rows)
    if words is not None:
        wanted = normalize_name(words)
        exact = [r for r in rows if normalize_name(name(r)) == wanted]
        found = exact or [r for r in rows if matches(words, [name(r)])]
        found = found or [r for r in rows if matches(" ".join(stems(words)), [name(r)])]
    if len(found) == 1:
        return found[0]
    names = [name(r) for r in (found or rows)][:SHOWN]
    return ToolOut(
        ok=False, facts={"a_demander": question, "choix": names or "rien pour l'instant"}
    )


def doubt(said: str, picked: Picked) -> ToolOut:
    """No single record: the choices, for the assistant to ask which one."""
    if picked.several:
        shown = picked.several[:SHOWN]
        return ToolOut(
            ok=False,
            facts={
                "a_demander": "Plusieurs fiches correspondent : demandez laquelle.",
                "nombre": len(picked.several),
                "plusieurs": [told(i) for i in shown],
            },
            cards=[card(i) for i in shown],
        )
    return ToolOut(
        ok=False,
        facts={
            "a_demander": (
                "Aucune fiche de ce nom : proposez les noms proches, sans choisir."
                if picked.near
                else "Aucune fiche de ce nom : demandez un autre nom ou un numéro."
            ),
            "cherche": said,
            "noms_proches": [told(i) for i in picked.near],
        },
        cards=[card(i) for i in picked.near],
    )
