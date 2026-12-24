"""A quote given to the assistant as a file or a photo (ADR-081): read in the background like on
its page (ADR-080), then saved and sent as the person asked. What was asked of a file stays true
until its reading is over: ``talk.resume`` goes on with it.

Saved without a question only when the file says everything and the sums hold. A doubt is asked,
with what was read; an amount that does not hold is corrected on the screen, beside the file."""

import uuid
from collections.abc import Sequence
from dataclasses import dataclass, replace
from datetime import date
from typing import Any

from pydantic import ValidationError
from sqlalchemy import select

from app.core.errors import ApiError
from app.db.models import AssistantEntry, AssistantFile, CrmClient, File, QuoteImport
from app.domain.assistant import euros, ref_in, ref_of, written_day
from app.domain.crm import matches, valid_until
from app.domain.quote_import import CHECK_PHOTO, kind_of
from app.schemas.assistant import CardOut, ToolOut
from app.schemas.crm import ClientIn
from app.schemas.crm_search import SearchItemOut
from app.schemas.quote_import import FoundOut, QuoteImportOut, QuoteImportSaveIn
from app.schemas.quotes import AddedLineIn
from app.services import credits, crm_quotes
from app.services import quote_import as svc
from app.services.assistant import arguments as arg
from app.services.assistant import consent, joined, sending
from app.services.assistant.asker import Asker
from app.services.assistant.clients import alike, client_card
from app.services.assistant.facts import credits_spent, said
from app.services.assistant.records import NEAR, again, card, pick, told
from app.services.crm_invoice_mail import recipients
from app.services.crm_search import by_kind

TOOL = "import_quote"
FILE = "import"  # the kind of the card of a file
OF_THE_FILE = "fichier"  # in the facts: which file was talked about
_ONCE = {"file", "drop", "read_again"}  # said for one call, never remembered

NO_FILE = "Joignez le devis avec le bouton « + » de la barre : un fichier, ou une photo."
CLOSED = "Ce compte ne lit pas les devis : il lui faut le CRM et « Voit les prix »."
GONE = "Ce devis a été supprimé depuis : joignez le fichier de nouveau."
ON_PHOTO = "C'est lu sur une photo : vérifiez le nom, le numéro, la date et les montants."
BAD_SIRET = "Le SIRET lu n'est pas valable : il n'est pas repris."
BAD_EMAIL = "L'adresse e-mail lue n'est pas valable : elle n'est pas reprise."
_SCREEN = "Ouvrez la relecture : le fichier est à côté, corrigez puis enregistrez."


# ---------- the files of the conversation --------------------------------------------------


def _card(record: File, item: QuoteImport, detail: str = "Devis joint") -> CardOut:
    href = f"/crm/devis/importer/{item.id}"
    return CardOut(kind=FILE, id=item.id, title=record.filename, detail=detail, href=href)


def given(ask: Asker, files: Sequence[uuid.UUID]) -> list[CardOut]:
    """The files that come with a question, already sent one by one."""
    cards = []
    for i in files:
        mine = joined.mine(ask, i)
        if mine is not None:
            cards.append(joined.card_of(*mine))
            continue
        if not (ask.crm and ask.prices):
            raise ApiError(403, "prices_hidden", CLOSED)
        item = svc.get_import(ask.db, i)  # one of « Importer un devis »
        cards.append(_card(ask.db.get_one(File, item.file_id), item))
    return cards


_Given = QuoteImport | AssistantFile  # the second: not read yet


def _file(ask: Asker, words: str | None) -> tuple[_Given, File] | ToolOut:
    rows = ask.db.execute(
        select(QuoteImport, File)
        .join(File, File.id == QuoteImport.file_id)
        .order_by(QuoteImport.created_at.desc())
    ).all()
    known: list[tuple[_Given, File]] = [(item, record) for item, record in rows]
    known += [(g, record) for g, record in joined.all_mine(ask) if g.went_to is None]
    ref = ref_in(words) if words else None
    if ref is not None:
        found = [k for k in known if k[0].id.hex.startswith(ref)]
    else:
        last = joined.last_given(ask)
        found = [k for k in known if k[0].id in last and not _is_saved(k[0])]
        found = found or [k for k in known if k[0].id in last]
        if words is not None:
            named = [k for k in known if matches(words, [k[1].filename, _named(k[0])])]
            waiting = [k for k in named if not _is_saved(k[0])]
            # « le devis joint » names nothing: the last one given
            found = [k for k in found if k in named] or waiting or found
    if len(found) == 1:
        return found[0]
    if not found:
        return ToolOut(ok=False, facts={"a_demander": NO_FILE})
    return ToolOut(
        ok=False,
        facts={
            "a_demander": "Plusieurs fichiers correspondent : demandez lequel.",
            "fichiers": [
                {"ref": ref_of(item.id), "nom": record.filename} for item, record in found[:NEAR]
            ],
        },
        cards=[
            _card(record, item) if isinstance(item, QuoteImport) else joined.card_of(item, record)
            for item, record in found[:NEAR]
        ],
    )


def _is_saved(item: _Given) -> bool:
    return isinstance(item, QuoteImport) and item.status == "saved"


def _named(item: _Given) -> str:
    if isinstance(item, AssistantFile):
        return ""
    found = item.found or {}
    return " ".join(filter(None, (found.get("client", {}).get("name"), found.get("number"))))


# ---------- what was asked of it -----------------------------------------------------------


def _asked(ask: Asker, item: QuoteImport, args: arg.QuoteFile) -> arg.QuoteFile:
    """All that was said of this file in the conversation, the last word on each point: « c'est
    pour Dupont » does not undo « et envoie-le »."""
    whole: dict[str, Any] = {}
    if ask.talk is not None:
        earlier = ask.db.scalars(
            select(AssistantEntry)
            .where(
                AssistantEntry.conversation_id == ask.talk.id,
                AssistantEntry.tool == TOOL,
                AssistantEntry.facts[OF_THE_FILE].astext == ref_of(item.id),
            )
            .order_by(AssistantEntry.seq)
        )
        for entry in earlier:
            whole |= _words(arg.QuoteFile.model_validate(entry.args or {}))
    return arg.QuoteFile.model_validate(whole | _words(args))


def _words(args: arg.QuoteFile) -> dict[str, Any]:
    return args.model_dump(exclude_none=True, exclude=_ONCE)


# ---------- the tool -----------------------------------------------------------------------


def import_quote(ask: Asker, args: arg.QuoteFile) -> ToolOut:
    found = _file(ask, args.file)
    if isinstance(found, ToolOut):
        return found
    item, record = found
    about = {OF_THE_FILE: ref_of(item.id)}
    try:
        out = (
            _go_on(ask, item, record, args)
            if isinstance(item, QuoteImport)
            else _begin(ask, item, record, args)
        )
    except ApiError as exc:  # what was asked of this file is remembered all the same
        ask.db.rollback()
        out = ToolOut(ok=False, facts={"probleme": exc.message})
    return out.model_copy(update={"facts": about | out.facts})


def _begin(ask: Asker, given: AssistantFile, record: File, args: arg.QuoteFile) -> ToolOut:
    """Just given: read as a quote (paid), under the same reference."""
    if args.drop:
        return ToolOut(ok=True, facts={"fait": joined.drop(ask, record)})
    given.went_to, given.went_id = "quote", given.id
    item = svc.start_stored(ask.db, ask.user, record, given.id, ask.queue)
    out = _go_on(ask, item, record, args)
    if item.status != "reading":
        return out
    return out.model_copy(update={"facts": out.facts | {"credits": credits_spent(ask, svc.ACTION)}})


def _go_on(ask: Asker, item: QuoteImport, record: File, args: arg.QuoteFile) -> ToolOut:
    if _being_read(ask, item):
        return _reading(item, f"Je lis « {record.filename} »")
    if item.status != "saved" and args.read_again:
        svc.read_again(ask.db, ask.user, item.id, ask.queue)
        return _reading(item, f"Je relis « {record.filename} »")
    if args.drop:
        return _drop(ask, item, record)
    wanted = _asked(ask, item, args)
    if item.status == "error":
        return _failed(ask, item, record)
    if item.status == "saved":
        return _saved(ask, item, args, wanted)
    return _read(ask, item, record, wanted)


def _reading(item: QuoteImport, what: str) -> ToolOut:
    words = f"{what} : je vous dis ici ce que j'y trouve."
    return ToolOut(ok=True, facts={"fait": words}, follows=[item.id])


def _being_read(ask: Asker, item: QuoteImport) -> bool:
    """While it is being read, its row is held until this call is in the journal: the worker,
    which writes there that it is over, then finds who waits for it."""
    if item.status == "reading":
        ask.db.refresh(item, with_for_update=True)
        if item.status == "reading":
            return True
        ask.db.commit()  # over meanwhile: nothing to hold
    return False


def _failed(ask: Asker, item: QuoteImport, record: File) -> ToolOut:
    sorry = f"Je n'ai pas pu lire « {record.filename} ». {item.error}"
    if item.error == svc.NO_TEXT:
        return ToolOut(ok=False, facts={"probleme": sorry}, cards=[_card(record, item)])
    price = credits.prices(ask.db)[svc.ACTION]
    cost = f" ({price} crédit{'s' if price > 1 else ''})" if price else ""
    waits = consent.first(
        ask, f"{sorry} Je recommence{cost} ?", "read_again", item.id, item.updated_at
    )
    if waits is not None:
        return waits.model_copy(update={"cards": [_card(record, item)]})
    svc.read_again(ask.db, ask.user, item.id, ask.queue)
    return _reading(item, f"Je relis « {record.filename} »")


def _drop(ask: Asker, item: QuoteImport, record: File) -> ToolOut:
    if item.status == "saved":
        return ToolOut(ok=False, facts={"probleme": svc.SAVED})
    waits = consent.first(
        ask, f"Je supprime « {record.filename} » sans l'enregistrer ?", "drop", item.id
    )
    if waits is not None:
        return waits.model_copy(update={"cards": [_card(record, item)]})
    name = record.filename
    svc.drop_import(ask.db, ask.user, item.id, ask.means.storage)
    return ToolOut(ok=True, facts={"fait": f"« {name} » est supprimé, rien n'est enregistré."})


# ---------- read: saved, or asked first ----------------------------------------------------


@dataclass(frozen=True)
class _Quote:
    """The quote as it would be saved."""

    number: str | None
    day: date
    title: str
    client_id: uuid.UUID | None  # None: a new client
    client: ClientIn | None
    named: str  # the client
    doubts: list[str]


def _read(ask: Asker, item: QuoteImport, record: File, wanted: arg.QuoteFile) -> ToolOut:
    seen = svc.import_out(ask.db, item)
    assert seen.found is not None  # it is read
    shown = _card(record, item, _summary(seen.found))
    facts = {"lu": _facts(seen.found)}
    wrong = [_note(n.on, n.text) for n in seen.found.notes if n.serious]
    if wrong:
        words = f"J'ai lu « {record.filename} », mais {' '.join(wrong)} {_SCREEN}"
        return ToolOut(ok=False, facts={"probleme": words, **facts}, cards=[shown])
    quote = _quote(ask, seen, wanted)
    if isinstance(quote, ToolOut):
        cards = quote.cards or [shown]
        return quote.model_copy(update={"facts": quote.facts | facts, "cards": cards})
    to = _address(ask, quote, wanted) if wanted.send else None
    other = svc.taken(ask.db, quote.number)
    agreed = False
    if not wanted.save or quote.doubts or other is not None:
        waits = consent.first(
            ask,
            _question(ask, seen.found, quote, wanted.stage, other, to),
            "import",
            item.id,
            quote.number,
            quote.day,
            quote.title,
            quote.client_id or quote.named,
            wanted.stage,
            seen.found.total_ht_cents,
            (to or "").casefold(),
        )
        if waits is not None:
            return waits.model_copy(update={"facts": waits.facts | facts, "cards": [shown]})
        agreed = True
    if other is not None:
        quote = replace(quote, number=None)
    try:
        data = _to_save(seen.found, quote, wanted)
    except ValidationError:  # more than a sentence can put right
        words = f"« {record.filename} » ne s'enregistre pas tel quel. {_SCREEN}"
        return ToolOut(ok=False, facts={"probleme": words, **facts}, cards=[shown])
    made = svc.save_import(ask.db, ask.user, item.id, data, ask.queue, by_assistant=True)
    amount = f" ({euros(made.total_ht_cents)} HT)"
    done = f"Le devis {made.number} de {made.client_name}{amount} est enregistré"
    done += "." if quote.client_id is not None else ", avec son client dans « Clients »."
    if not wanted.send:
        return _shown(ask, made.id, done)
    try:
        if agreed and to is not None:
            out = sending.send_quote(ask, made.id, to)
        else:
            out = _send(ask, made.id, wanted)
    except ApiError as exc:  # saved all the same
        ask.db.rollback()
        out = ToolOut(ok=False, facts={"probleme": exc.message})
    return _after(done, out)


def _shown(ask: Asker, quote_id: uuid.UUID, done: str) -> ToolOut:
    saved = again(ask, "quote", quote_id)
    if saved is None:
        return ToolOut(ok=False, facts={"probleme": GONE})
    draft = crm_quotes.one_quote(ask.db, quote_id).stage == "draft"
    return ToolOut(
        ok=True,
        facts={"fait": done, "document": saved.title, "detail": saved.detail},
        open=saved.href,
        cards=[card(saved, draft=draft)],
    )


def _send(ask: Asker, quote_id: uuid.UUID, wanted: arg.QuoteFile) -> ToolOut:
    args = arg.Sending(what=ref_of(quote_id), kind="quote", to=wanted.to)
    return sending.send_document(ask, args)


def _after(done: str, out: ToolOut) -> ToolOut:
    """Saved, then sent or asked about: both are told."""
    words = " ".join(filter(None, (done, out.facts.get("fait"))))
    return out.model_copy(update={"facts": out.facts | {"fait": words}})


def _saved(ask: Asker, item: QuoteImport, args: arg.QuoteFile, wanted: arg.QuoteFile) -> ToolOut:
    if item.quote_id is None:
        return ToolOut(ok=False, facts={"probleme": GONE})
    left = crm_quotes.one_quote(ask.db, item.quote_id).sent_at is not None
    if args.send or (wanted.send and not left):  # asked before, and done: not asked again
        return _send(ask, item.quote_id, wanted)
    return _shown(ask, item.quote_id, "Ce devis est déjà enregistré.")


# ---------- the quote as it would be saved -------------------------------------------------


def _quote(ask: Asker, seen: QuoteImportOut, wanted: arg.QuoteFile) -> _Quote | ToolOut:
    """What the file says, completed by the person; or what to ask."""
    found = seen.found
    assert found is not None
    day = wanted.issued_on or found.issued_on
    name = wanted.client or found.client.get("name")
    missing = []
    if name is None:
        missing.append("à qui il est destiné")
    if day is None:
        missing.append("sa date")
    if name is None or day is None:
        asked = f"J'ai lu ce devis ({_summary(found)}), mais pas {' ni '.join(missing)} : "
        asked += "pouvez-vous compléter ?"
        return ToolOut(ok=False, facts={"a_demander": asked})
    whose = _whose(ask, seen, wanted, name)
    if isinstance(whose, ToolOut):
        return whose
    client_id, named = whose
    doubts = _doubts(seen, wanted)
    client = None
    # the address of the quote completes the record of the client it names, never another's
    if client_id is None or client_id in {c.id for c in seen.clients}:
        client, dropped = _client_in(named, found.client)
        doubts += dropped
    title = wanted.title or found.title or found.lines[0].label
    return _Quote(wanted.number or found.number, day, title, client_id, client, named, doubts)


def _whose(
    ask: Asker, seen: QuoteImportOut, wanted: arg.QuoteFile, name: str
) -> tuple[uuid.UUID | None, str] | ToolOut:
    """The client of the CRM, or None for a new one, with its name. Never made twice."""
    if wanted.another:
        return None, name
    if wanted.client is not None:
        picked = pick(ask, wanted.client, ["client"])
        if picked.one is not None:
            return picked.one.id, picked.one.title
        if picked.several:
            return _which(wanted.client, picked.several)
    elif len(seen.clients) == 1:
        return seen.clients[0].id, seen.clients[0].name
    elif seen.clients:
        same = {c.id for c in seen.clients}
        return _which(name, [i for i in by_kind(ask.db, "client", "") if i.id in same])
    close = alike(ask, name)
    if close:
        return ToolOut(
            ok=False,
            facts={
                "a_demander": f"Ce devis est pour « {name} ». {close[0].name} est déjà dans vos "
                "clients : c'est ce client, ou un nouveau ?",
                "si_nouveau": "another",
                "clients": [{"ref": ref_of(c.id), "nom": c.name} for c in close],
            },
            cards=[client_card(c) for c in close],
        )
    return None, name


def _which(name: str, several: list[SearchItemOut]) -> ToolOut:
    return ToolOut(
        ok=False,
        facts={
            "a_demander": f"Plusieurs de vos clients s'appellent « {name} » : lequel ?",
            "clients": [told(i) for i in several[:NEAR]],
        },
        cards=[card(i) for i in several[:NEAR]],
    )


def _client_in(name: str, read: dict[str, str]) -> tuple[ClientIn, list[str]]:
    """The client as the quote writes it, without what is not valid."""
    fields = ("siret", "address_line", "postal_code", "city", "phone", "email")
    kept = {f: read[f] for f in fields if read.get(f)}
    kind = kind_of(name, kept.get("siret"))
    try:
        return ClientIn(kind=kind, name=name, **kept), []
    except ValidationError as exc:
        wrong = {str(e["loc"][0]) for e in exc.errors()}
    kept = {f: v for f, v in kept.items() if f not in wrong}
    words = [t for f, t in (("siret", BAD_SIRET), ("email", BAD_EMAIL)) if f in wrong]
    return ClientIn(kind=kind, name=name, **kept), words


def _to_save(found: FoundOut, quote: _Quote, wanted: arg.QuoteFile) -> QuoteImportSaveIn:
    return QuoteImportSaveIn(
        client_id=quote.client_id,
        client=quote.client,
        contact_name=found.client.get("contact_name"),
        site_address=found.site_address,
        title=quote.title,
        number=quote.number,
        issued_on=quote.day,
        validity_days=found.validity_days,
        vat_bp=found.vat_bp,
        lines=[AddedLineIn(**line.model_dump()) for line in found.lines],
        stage=wanted.stage or "draft",
    )


def _address(ask: Asker, quote: _Quote, wanted: arg.QuoteFile) -> str | None:
    """Where it would leave: said by the person, else the client's. None: asked once saved."""
    if wanted.to is not None:
        written = sending.ADDRESS.search(wanted.to)
        return written.group().strip(".") if written else None
    client = ask.db.get(CrmClient, quote.client_id) if quote.client_id else None
    if client is not None and client.email:
        return client.email
    if quote.client is not None and quote.client.email:
        return quote.client.email
    people = recipients(ask.db, client)
    return people[0].email if people else None


# ---------- said ---------------------------------------------------------------------------


def _count(lines: int) -> str:
    return f"{lines} ligne{'s' if lines > 1 else ''}"


def _summary(found: FoundOut) -> str:
    """« Syndic Les Tilleuls · EG-2025-041 · 430,00 € HT »."""
    total = f"{euros(found.total_ht_cents)} HT" if found.lines else None
    parts = (found.client.get("name"), found.number, total)
    return " · ".join(p for p in parts if p) or "Devis joint"


def _facts(found: FoundOut) -> dict[str, Any]:
    return said(
        client=found.client.get("name"),
        numero=found.number,
        date=written_day(found.issued_on) if found.issued_on else None,
        objet=found.title,
        total_ht=euros(found.total_ht_cents),
        lignes=[
            f"{line.label} : {line.quantity} {line.unit} à {euros(line.price_cents)}"
            for line in found.lines[:15]
        ],
    )


def _note(on: str, text: str) -> str:
    """« Ligne 2 : … »"""
    return f"ligne {int(on[6:]) + 1} : {text}" if on.startswith("lines.") else text


def _doubts(seen: QuoteImportOut, wanted: arg.QuoteFile) -> list[str]:
    """What to look at before saying yes, but what the person has just said."""
    assert seen.found is not None
    answered = {"client.name", "issued_on"} | ({"number"} if wanted.number else set())
    notes = [n for n in seen.found.notes if n.text != CHECK_PHOTO and n.on not in answered]
    words = [_note(n.on, n.text) for n in notes]
    return [t[:1].upper() + t[1:] for t in words] + ([ON_PHOTO] if seen.photo else [])


_AS = {"sent": " comme déjà envoyé", "accepted": " comme déjà accepté"}


def _question(
    ask: Asker, found: FoundOut, quote: _Quote, stage: str | None, other: str | None, to: str | None
) -> str:
    whose = quote.named + ("" if quote.client_id else " (nouveau client)")
    number = f" {quote.number}" if quote.number else ""
    words = f"J'ai lu le devis{number} du {written_day(quote.day)} pour {whose} : "
    words += f"« {quote.title} », {_count(len(found.lines))}, {euros(found.total_ht_cents)} HT."
    words = " ".join([words, *quote.doubts])
    ending = f"Je l'enregistre{_AS.get(stage or '', '')}"
    if other is not None:
        words += f" Vous avez déjà un devis {quote.number} (« {other} ») : c'est peut-être le même."
        ending += " quand même, avec un numéro de Pilao"
    if to is not None:
        late = sending.over(valid_until(quote.day, found.validity_days), ask.today)
        ending += f" et je l'envoie à {to}" + (f" ({late})" if late else "")
    return f"{words} {ending} ?"
