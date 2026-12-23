"""Which record the words name: one, or a question. Nothing is opened on a doubt."""

import re
import uuid
from collections.abc import Sequence
from dataclasses import dataclass, field

from app.domain.assistant import (
    close_enough,
    holds_words,
    kind_said,
    ref_in,
    ref_of,
    said_words,
)
from app.domain.crm import normalize_name
from app.schemas.assistant import CardOut, ToolOut
from app.schemas.crm_search import SearchItemOut, SearchKind
from app.services.assistant.asker import Asker
from app.services.crm_search import by_kind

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
}


@dataclass(frozen=True)
class Picked:
    one: SearchItemOut | None = None
    several: list[SearchItemOut] = field(default_factory=list)
    near: list[SearchItemOut] = field(default_factory=list)  # nothing matches: the close names


def _all(ask: Asker, kinds: Sequence[SearchKind], words: str) -> list[SearchItemOut]:
    return [item for kind in kinds for item in by_kind(ask.db, kind, words)]


def _texts(item: SearchItemOut) -> list[str]:
    return [item.title, item.detail]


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
