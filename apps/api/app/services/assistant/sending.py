"""A quote, an invoice or an order sent by e-mail for the person (ADR-077): the same e-mail as
the screen's, with the PDF, after their « oui » to the exact document and address. A draft
invoice is issued first, a draft order placed first: the question says so."""

import re
import uuid
from dataclasses import dataclass
from datetime import date
from typing import Any

from pydantic import ValidationError

from app.db.models import CrmClient, CrmInvoice, CrmSupplier, Organization
from app.domain.assistant import euros, long_day, ref_of, written_day
from app.domain.crm import matches, valid_until
from app.schemas.assistant import ToolOut
from app.schemas.crm import ClientIn
from app.schemas.crm_billing import EmailDraftOut, InvoiceMailIn, RecipientOut
from app.schemas.crm_search import SearchItemOut, SearchKind
from app.services import (
    crm_clients,
    crm_invoice_mail,
    crm_invoices,
    crm_order_files,
    crm_orders,
    crm_post,
    crm_quote_mail,
    crm_quotes,
)
from app.services.assistant import arguments as arg
from app.services.assistant import consent
from app.services.assistant.asker import Asker
from app.services.assistant.facts import said
from app.services.assistant.records import card, doubt, one_of, pick
from app.services.documents import PARIS

_SENT: tuple[SearchKind, ...] = ("quote", "invoice", "order")
ADDRESS = re.compile(r"[^\s@<>,;]+@[^\s@<>,;]+\.[^\s@<>,;]+")
CHORUS = "Client public : la facture se dépose aussi sur Chorus Pro, depuis sa page."


@dataclass(frozen=True)
class _Letter:
    """What leaves, before anything is done: said in the question, then sent."""

    kind: crm_post.Posted
    record_id: uuid.UUID
    named: str  # « le devis D-2026-0012 de Dupont SA (936,00 € HT) »
    first: str  # what is done before: « J'émets … avec son numéro définitif et je l'envoie »
    people: list[RecipientOut]
    amount: int | None
    client_id: uuid.UUID | None = None
    before: str | None = None  # « déjà envoyé le … »
    warning: str | None = None  # « il n'est plus valable depuis le … »
    known: dict[str, Any] | None = None


def _asked(question: str, item: SearchItemOut, **more: Any) -> ToolOut:
    return ToolOut(ok=False, facts={"a_demander": question, **more}, cards=[card(item)])


def _already(sent_at: Any, sent_to: str | None) -> str | None:
    if sent_at is None:
        return None
    return f"déjà envoyé le {long_day(sent_at.astimezone(PARIS).date())}" + (
        f" à {sent_to}" if sent_to else ""
    )


def over(until: date | None, today: date) -> str | None:
    """A quote whose validity is over: said before it leaves."""
    if until is None or until >= today:
        return None
    return f"il n'est plus valable depuis le {written_day(until)}"


def _quote(ask: Asker, item: SearchItemOut) -> _Letter:
    out = crm_quotes.one_quote(ask.db, item.id)
    amount = f" ({euros(out.total_ht_cents)} HT)" if out.total_ht_cents is not None else ""
    named = f"le devis {out.number} de {out.client_name or 'ce client'}{amount}"
    return _Letter(
        "quote",
        out.id,
        named,
        f"J'envoie {named}",
        crm_quote_mail.who(ask.db, crm_quotes.get_quote(ask.db, out.id)),
        out.total_ht_cents,
        client_id=out.client_id,
        before=_already(out.sent_at, out.sent_to),
        warning=over(valid_until(out.issued_on, out.validity_days), ask.today),
    )


def _invoice(ask: Asker, item: SearchItemOut) -> _Letter | ToolOut:
    out = crm_invoices.one_invoice(ask.db, item.id)
    client = ask.db.get_one(CrmClient, out.client_id)
    word = "l'avoir" if out.kind == "credit" else "la facture"
    amount = f"{euros(abs(out.total_ttc_cents))} TTC"
    if out.status == "draft":
        if out.missing:
            labels = ", ".join(m.label for m in out.missing)
            return _asked(f"Avant d'émettre cette facture, il manque : {labels}.", item)
        named = f"{word} de {out.client_name} ({amount})"
        first = f"J'émets {named} avec son numéro définitif, puis je l'envoie"
    else:
        named = f"{word} {out.number} de {out.client_name} ({amount})"
        first = f"J'envoie {named}"
    return _Letter(
        "invoice",
        out.id,
        named,
        first,
        crm_invoice_mail.recipients(ask.db, client),
        out.total_ttc_cents,
        client_id=client.id,
        before=_already(out.sent_at, out.sent_to),
        known={"a_savoir": CHORUS} if client.kind == "public" else None,
    )


def _order(ask: Asker, item: SearchItemOut) -> _Letter:
    order = crm_orders.get_order(ask.db, item.id)
    supplier = ask.db.get_one(CrmSupplier, order.supplier_id)
    draft = order.status == "draft"
    total = crm_orders.order_out(ask.db, order, ask.today).total_ht_cents
    number = "" if draft else f" {order.number}"
    named = f"la commande{number} à {supplier.name} ({euros(total)} HT)"
    people = [RecipientOut(name=supplier.name, email=supplier.email)] if supplier.email else []
    return _Letter(
        "order",
        order.id,
        named,
        f"Je passe {named} et j'envoie le bon de commande" if draft else f"J'envoie {named}",
        people,
        total,
        before=_already(order.sent_at, order.sent_to),
    )


def _address(ask: Asker, letter: _Letter, to: str | None) -> tuple[str | None, str | None]:
    """The address, else the question to ask."""
    if to is None:
        if letter.people:
            return letter.people[0].email, None
        return None, f"Aucune adresse e-mail pour {letter.named} : à quelle adresse l'envoyer ?"
    written = ADDRESS.search(to)
    if written is not None:
        return written.group().strip("."), None
    named = [p for p in letter.people if matches(to, [p.name])]
    if len(named) == 1:
        return named[0].email, None
    return None, f"Je n'ai pas d'adresse e-mail pour « {to} » : laquelle ?"


def _text(draft: EmailDraftOut, note: str | None) -> str:
    if note is None:
        return draft.message
    head, closing, end = draft.message.rpartition("\n\nCordialement,")
    return f"{head}\n\n{note}{closing}{end}"


def _keep_address(ask: Asker, letter: _Letter, to: str) -> bool:
    """The first address of a client without any is written on its record."""
    if letter.client_id is None or letter.people:
        return False
    client = crm_clients.get_client(ask.db, letter.client_id)
    data = {f: getattr(client, f) for f in ClientIn.model_fields} | {"email": to}
    crm_clients.update_client(ask.db, ask.user, client.id, ClientIn(**data))
    return True


def _draft_mail(ask: Asker, letter: _Letter) -> EmailDraftOut:
    if letter.kind == "quote":
        return crm_quote_mail.one_draft(ask.db, letter.record_id)
    if letter.kind == "invoice":
        return crm_invoice_mail.one_draft(ask.db, ask.user, letter.record_id, "send")
    return crm_order_files.draft_email(ask.db, letter.record_id)


def _ready(ask: Asker, letter: _Letter) -> None:
    """The number and the file of a draft: given by issuing the invoice, placing the order."""
    draft = "draft"
    if letter.kind == "invoice" and ask.db.get_one(CrmInvoice, letter.record_id).status == draft:
        crm_invoices.issue(ask.db, ask.user, letter.record_id, ask.queue)
    if letter.kind == "order" and crm_orders.get_order(ask.db, letter.record_id).status == draft:
        crm_orders.place(ask.db, ask.user, letter.record_id, ask.queue)


def _remind(ask: Asker, item: SearchItemOut, args: arg.Sending) -> ToolOut:
    out = crm_invoices.one_invoice(ask.db, item.id)
    if out.status != "issued" or out.remaining_cents <= 0:
        return _asked("Cette facture n'est pas à relancer : elle est payée, ou pas émise.", item)
    draft = crm_invoice_mail.one_draft(ask.db, ask.user, out.id, "reminder")
    named = f"la facture {out.number} de {out.client_name}"
    letter = _Letter("invoice", out.id, named, "", draft.recipients, out.remaining_cents)
    to, question = _address(ask, letter, args.to)
    if to is None:
        return _asked(question or "", item)
    left = f"{euros(out.remaining_cents)} TTC à payer, échéance le {long_day(out.due_on)}"
    waits = consent.first(
        ask,
        f"J'envoie la relance numéro {draft.level} pour {named} ({left}) à {to} ?",
        "remind",
        out.id,
        to,
        out.remaining_cents,
        args.note,
    )
    if waits is not None:
        return waits.model_copy(update={"cards": [card(item)]})
    data = InvoiceMailIn(to=to, subject=draft.subject, message=_text(draft, args.note))
    crm_invoice_mail.remind(ask.db, ask.user, out.id, data, ask.means.mailer, ask.means.storage)
    return ToolOut(
        ok=True,
        facts={"fait": f"Relance numéro {draft.level} envoyée.", "envoye_a": to},
        open=item.href,
        cards=[card(item)],
    )


def send_document(ask: Asker, args: arg.Sending) -> ToolOut:
    kinds: tuple[SearchKind, ...] = ("invoice",) if args.reminder else _SENT
    picked = pick(ask, args.what, [args.kind] if args.kind else list(kinds))
    item = picked.one
    if item is None:
        return doubt(args.what, picked)
    if args.reminder:
        return _remind(ask, item, args)
    prepare = {"quote": _quote, "invoice": _invoice, "order": _order}[item.kind]
    letter = prepare(ask, item)
    if isinstance(letter, ToolOut):
        return letter
    to, question = _address(ask, letter, args.to)
    if to is None:
        return _asked(question or "", item)
    others = [f"{p.name} : {p.email}" for p in letter.people if p.email != to]
    notes = [f"il est {letter.before}"] if letter.before else []
    notes += [letter.warning] if letter.warning else []
    noted = f" ({', '.join(notes)})" if notes else ""
    waits = consent.first(
        ask,
        f"{letter.first} à {to}{noted} ?",
        "send",
        letter.kind,
        letter.record_id,
        to.casefold(),
        letter.amount,
        args.note,
        **said(autres_adresses=others or None, phrase_ajoutee=args.note, **(letter.known or {})),
    )
    if waits is not None:
        return waits.model_copy(update={"cards": [card(item)]})
    return _leave(ask, item, letter, to, args.note)


def send_quote(ask: Asker, quote_id: uuid.UUID, to: str) -> ToolOut:
    """A quote the person has just said yes to send to this address."""
    item = one_of(ask, ref_of(quote_id), ["quote"])
    return item if isinstance(item, ToolOut) else _leave(ask, item, _quote(ask, item), to, None)


def _leave(ask: Asker, item: SearchItemOut, letter: _Letter, to: str, note: str | None) -> ToolOut:
    try:
        checked = InvoiceMailIn(to=to, subject="-", message="-")
    except ValidationError:
        return _asked(f"L'adresse « {to} » n'est pas bonne : pouvez-vous la redire ?", item)
    _ready(ask, letter)
    draft = _draft_mail(ask, letter)
    data = InvoiceMailIn(to=checked.to, subject=draft.subject, message=_text(draft, note))
    work = crm_post.deliver(
        ask.db,
        ask.user,
        letter.kind,
        letter.record_id,
        data,
        ask.means.mailer,
        ask.means.storage,
    )
    kept = _keep_address(ask, letter, to)
    now = pick(ask, ref_of(letter.record_id), [item.kind]).one or item
    org = ask.db.get_one(Organization, ask.org.id)
    return ToolOut(
        ok=True,
        facts=said(
            fait=(
                "Envoyé par e-mail avec son PDF."
                if work is None
                else "Le PDF se prépare : l'e-mail part avec lui dans une minute. Pilao le dira ici."
            ),
            document=now.title,
            detail=now.detail,
            envoye_a=to,
            copie_a=crm_invoice_mail.company_email(org, ask.user),
            adresse_gardee="écrite sur la fiche du client" if kept else None,
            **(letter.known or {}),
        ),
        open=now.href,
        cards=[card(now)],
        follows=[work] if work is not None else [],
    )
