"""What the person orders on the CRM's records (ADR-077), through the services of the screens and
with their refusals. What can be undone is done at once and told; what is final (a number given,
a credit note, a deletion) waits for their « oui »."""

import uuid
from collections.abc import Sequence
from decimal import Decimal
from typing import Any

from app.core.errors import ApiError
from app.db.models import CrmClient
from app.domain.assistant import euros, long_day, number_said, said_words
from app.domain.crm import matches, normalize_name
from app.domain.crm_billing import round_cents
from app.domain.page_search import stems
from app.schemas.assistant import CardOut, ToolOut
from app.schemas.crm import ContractIn, ContractStatus, QuoteCopyIn, StageIn
from app.schemas.crm_billing import InvoiceOut, MarkSentIn, PaymentIn
from app.schemas.crm_execution import AgentIn, ProductIn, ProjectIn
from app.schemas.crm_logistics import (
    AdjustIn,
    CountIn,
    OrderOut,
    OrderTermsIn,
    ReceivedIn,
    ReceiveIn,
    ReceiveLineIn,
)
from app.schemas.crm_search import SearchItemOut, SearchKind
from app.services import (
    crm_contracts,
    crm_invoice_mail,
    crm_invoices,
    crm_order_files,
    crm_orders,
    crm_projects,
    crm_quotes,
    crm_stock,
    crm_team,
    quote_links,
)
from app.services.assistant import arguments as arg
from app.services.assistant import consent
from app.services.assistant.asker import Asker
from app.services.assistant.facts import quantity, said
from app.services.assistant.records import again, card, one_of
from app.services.assistant.visits import add_to, agents_named

BY_VOICE = "Dit à l'assistant"
_WHY = "Perdu pourquoi : trop cher, délai, un concurrent, sans suite, autre raison ?"
_HOW = "Payée comment : virement, chèque, espèces, carte ou prélèvement ?"


def done(ask: Asker, kind: SearchKind, record_id: uuid.UUID, text: str, **facts: Any) -> ToolOut:
    """What was done, and the record as it is now, opened."""
    item = again(ask, kind, record_id)
    return ToolOut(
        ok=True,
        facts=said(
            fait=text,
            fiche=item.title if item else None,
            detail=item.detail if item else None,
            **facts,
        ),
        open=item.href if item else None,
        cards=[card(item)] if item else [],
    )


def asks(question: str, item: SearchItemOut | None = None, **facts: Any) -> ToolOut:
    cards = [card(item)] if item else []
    return ToolOut(ok=False, facts=said(a_demander=question, **facts), cards=cards)


def sure(ask: Asker, item: SearchItemOut, question: str, *deed: object) -> ToolOut | None:
    waits = consent.first(ask, question, *deed, item.id)
    return waits.model_copy(update={"cards": [card(item)]}) if waits is not None else None


# ---------- the quotes ---------------------------------------------------------------------


def _from_quote(ask: Asker, item: SearchItemOut, step: str) -> ToolOut:
    quote = crm_quotes.get_quote(ask.db, item.id)
    if step == "project":
        project, made = crm_projects.from_quote(ask.db, ask.user, quote)
        text = "Chantier créé : il reste à lui donner ses dates." if made else "Déjà créé."
        return done(ask, "project", project.id, text)
    contract, made = crm_contracts.from_quote(ask.db, ask.user, quote)
    text = "Contrat créé avec le montant du devis, compté à l'année : à relire." if made else ""
    return done(ask, "contract", contract.id, text or "Déjà créé.")


def _link(ask: Asker, item: SearchItemOut) -> ToolOut:
    """By SMS or WhatsApp, the message leaves from the person's own phone: a card holds the
    buttons. The address of the client's page is made when one is touched, never kept here."""
    quote = crm_quotes.get_quote(ask.db, item.id)
    if quote.stage == "accepted":
        return asks("Ce devis est déjà accepté : que faut-il envoyer au client ?", item)
    quote_links.can_share(ask.db, quote)
    share = CardOut(
        kind="share",
        id=quote.id,
        title=f"Envoyer le devis {quote.number}",
        detail=quote.number,
        href=item.href,
    )
    text = "Le message est prêt : touchez « Envoyer par SMS ou WhatsApp »."
    return ToolOut(ok=True, facts={"fait": text, "devis": item.title}, cards=[share])


def _answered(ask: Asker, item: SearchItemOut) -> ToolOut:
    client = crm_quotes.one_quote(ask.db, item.id).client
    waiting = [q for q in (client.questions if client else []) if q.answered_at is None]
    if not waiting:
        return asks("Le client n'a aucune question sans réponse sur ce devis. Lequel ?", item)
    for q in waiting:
        quote_links.question_answered(ask.db, ask.user, item.id, q.id)
    return done(ask, "quote", item.id, "Noté : vous avez répondu au client.")


def change_quote(ask: Asker, args: arg.QuoteStep) -> ToolOut:
    item = one_of(ask, args.what, ["quote"])
    if isinstance(item, ToolOut):
        return item
    if args.step == "link":
        return _link(ask, item)
    if args.step == "answered":
        return _answered(ask, item)
    if args.step in ("project", "contract"):
        return _from_quote(ask, item, args.step)
    if args.step == "copy":
        copied = crm_quotes.copy_quote(ask.db, ask.user, item.id, QuoteCopyIn(), ask.queue)
        return done(ask, "quote", copied.id, "Copié : un nouveau brouillon, au numéro suivant.")
    if args.step == "delete":
        question = f"Je supprime « {item.title} » ({item.detail}) ?"
        waits = sure(ask, item, question, "delete", "quote")
        if waits is not None:
            return waits
        crm_quotes.delete_quote(ask.db, ask.user, item.id, ask.means.storage)
        facts = {"fait": f"Devis « {item.title} » supprimé."}
        return ToolOut(ok=True, facts=facts, open="/crm/devis")
    if args.step == "lost" and args.reason is None:
        return asks(_WHY, item)
    stage = StageIn(stage=args.step, lost_reason=args.reason)
    crm_quotes.set_stage(ask.db, ask.user, item.id, stage)
    text = {
        "sent": "Noté comme envoyé.",
        "accepted": "Noté comme accepté.",
        "lost": "Noté comme perdu.",
        "draft": "Remis en brouillon.",
    }[args.step]
    more = (
        "planifier le chantier, faire le contrat ou facturer" if stage.stage == "accepted" else None
    )
    return done(ask, "quote", item.id, text, ensuite_possible=more)


# ---------- the invoices -------------------------------------------------------------------


def _paid(ask: Asker, item: SearchItemOut, args: arg.InvoiceStep) -> ToolOut:
    invoice = crm_invoices.one_invoice(ask.db, item.id)
    amount = invoice.remaining_cents
    if args.amount_euros is not None:
        if ask.told(args.amount_euros) is None:
            return asks("Quel montant est arrivé ?", item)
        amount = round_cents(args.amount_euros * 100)
    if invoice.status == "issued" and invoice.remaining_cents <= 0:
        return asks("Cette facture est déjà payée en entier.", item)
    if args.method is None and invoice.status == "issued":
        return asks(_HOW, item, reste_a_payer=euros(invoice.remaining_cents))
    paid = PaymentIn(
        paid_on=args.day or ask.today,
        amount_cents=max(amount, 1),
        method=args.method or "transfer",
        note=BY_VOICE,
    )
    now = crm_invoices.add_payment(ask.db, ask.user, item.id, paid)
    left = now.remaining_cents
    return done(
        ask,
        "invoice",
        item.id,
        f"Paiement de {euros(amount)} noté au {long_day(paid.paid_on)}.",
        reste_a_payer=euros(left) if left else "rien, elle est payée",
    )


def _unpaid(ask: Asker, item: SearchItemOut, invoice: InvoiceOut) -> ToolOut:
    """The last payment noted, taken back."""
    if not invoice.payments:
        return asks("Aucun paiement n'est noté sur cette facture. Laquelle ?", item)
    last = max(invoice.payments, key=lambda p: p.created_at)
    amount = f"{euros(last.amount_cents)} noté au {long_day(last.paid_on)}"
    waits = sure(ask, item, f"J'enlève le paiement de {amount} ?", "unpaid", last.id)
    if waits is not None:
        return waits
    crm_invoices.delete_payment(ask.db, ask.user, item.id, last.id)
    return done(ask, "invoice", item.id, "Paiement enlevé.")


def change_invoice(ask: Asker, args: arg.InvoiceStep) -> ToolOut:
    item = one_of(ask, args.what, ["invoice"])
    if isinstance(item, ToolOut):
        return item
    if args.step == "paid":
        return _paid(ask, item, args)
    if args.step == "sent":
        crm_invoice_mail.mark_sent(ask.db, ask.user, item.id, MarkSentIn(how="manual"))
        return done(ask, "invoice", item.id, "Notée comme envoyée.")
    if args.step == "copy":
        copied = crm_invoices.copy(ask.db, ask.user, item.id)
        return done(ask, "invoice", copied.id, "Copiée : un nouveau brouillon.")
    invoice = crm_invoices.one_invoice(ask.db, item.id)
    if args.step == "unpaid":
        return _unpaid(ask, item, invoice)
    named = f"la facture {invoice.number or ''} de {invoice.client_name}".replace("  ", " ")
    amount = f"{euros(invoice.total_ttc_cents)} TTC"
    if args.step == "issue":
        if invoice.status == "draft" and invoice.missing:
            labels = ", ".join(m.label for m in invoice.missing)
            return asks(f"Avant d'émettre cette facture, il manque : {labels}.", item)
        question = f"J'émets {named} ({amount}) avec son numéro définitif ?"
        if invoice.status == "draft":  # already issued: the service says so
            waits = sure(ask, item, question, "issue", invoice.total_ttc_cents)
            if waits is not None:
                return waits
        issued = crm_invoices.issue(ask.db, ask.user, item.id, ask.queue)
        text = f"Facture émise : {issued.number}. Son PDF se prépare."
        return done(ask, "invoice", item.id, text, ensuite_possible="l'envoyer par e-mail")
    if args.step == "cancel":
        question = f"J'annule {named} ({amount}) par un avoir ?"
        waits = sure(ask, item, question, "credit", invoice.total_ttc_cents)
        if waits is not None:
            return waits
        credit = crm_invoices.cancel(ask.db, ask.user, item.id, ask.queue)
        return done(ask, "invoice", credit.id, f"Avoir {credit.number} émis.")
    waits = sure(ask, item, f"Je supprime ce brouillon : {named} ({amount}) ?", "delete", "invoice")
    if waits is not None:
        return waits
    crm_invoices.delete_invoice(ask.db, ask.user, item.id)
    return ToolOut(ok=True, facts={"fait": "Brouillon supprimé."}, open="/crm/factures")


# ---------- the orders and the stock -------------------------------------------------------


def _prepared(ask: Asker) -> ToolOut:
    out = crm_orders.prepare(ask.db, ask.user)
    if not out.orders and not out.without_supplier:
        return ToolOut(ok=True, facts={"fait": "Rien à commander."}, open="/crm/commandes")
    found = [i for o in out.orders if (i := again(ask, "order", o.id)) is not None]
    return ToolOut(
        ok=True,
        facts=said(
            fait=f"{len(out.orders)} commande(s) en brouillon : à relire avant de les passer.",
            commandes=[f"{o.supplier.name} : {euros(o.total_ht_cents)} HT" for o in out.orders],
            sans_fournisseur=out.without_supplier or None,
        ),
        open=found[0].href if len(found) == 1 else "/crm/commandes",
        cards=[card(i) for i in found[:5]],
    )


def _counted(
    ask: Asker, order: OrderOut, args: arg.OrderStep
) -> dict[uuid.UUID, Decimal] | ToolOut:
    """The lines of the order named, with the quantity said for each."""
    counts: dict[uuid.UUID, Decimal] = {}
    for given in args.lines:
        at = line_named([x.label for x in order.lines], given.article)
        if at is None:
            names = ", ".join(x.label for x in order.lines[:10])
            return asks(f"« {given.article} » : quelle ligne de la commande ? {names}")
        if args.step == "correct" and not heard(ask, given.quantity):
            return asks(f"« {order.lines[at].label} » : combien ?")
        counts[order.lines[at].id] = given.quantity
    if args.step == "correct" and not counts:
        return asks("Quel article corriger, et combien en avez-vous reçu ?")
    return counts


def _arrived(
    ask: Asker,
    item: SearchItemOut,
    named: str,
    order: OrderOut,
    counts: dict[uuid.UUID, Decimal],
) -> ToolOut:
    """A delivery in part: only what came, never more than what was still to come."""
    told = []
    for line in order.lines:
        came = counts.get(line.id)
        if not came:
            continue
        left = Decimal(line.quantity) - Decimal(line.received_qty)
        if came > left:
            return asks(
                f"« {line.label} » : il en reste {quantity(left)} à recevoir. Combien ?", item
            )
        told.append(f"{line.label} × {quantity(came)}")
    if not told:
        return asks("Qu'est-ce qui est arrivé, et combien ?", item)
    question = f"Arrivé pour {named} : {', '.join(told)}. Je le note ?"
    waits = sure(ask, item, question, "received", *told)
    if waits is not None:
        return waits
    lines = [ReceiveLineIn(line_id=k, quantity=q) for k, q in counts.items() if q > 0]
    now = crm_orders.receive(ask.db, ask.user, item.id, ReceiveIn(lines=lines))
    text = "Réception notée : le stock est à jour."
    still = [
        f"{x.label} × {quantity(Decimal(x.quantity) - Decimal(x.received_qty))}"
        for x in now.lines
        if Decimal(x.received_qty) < Decimal(x.quantity)
    ]
    return done(ask, "order", item.id, text, encore_attendu=still or None)


def _corrected(ask: Asker, item: SearchItemOut, counts: dict[uuid.UUID, Decimal]) -> ToolOut:
    for line_id, number in counts.items():
        data = ReceivedIn(received_qty=number)
        crm_orders.correct_received(ask.db, ask.user, item.id, line_id, data)
    return done(ask, "order", item.id, "Réception corrigée : le stock aussi.")


def _terms(ask: Asker, item: SearchItemOut, order: OrderOut, args: arg.OrderStep) -> ToolOut:
    if args.day is None and args.note is None:
        return asks("Quelle nouvelle date de livraison, ou quelle note ?", item)
    data = OrderTermsIn(expected_on=args.day or order.expected_on, note=args.note or order.note)
    crm_orders.set_terms(ask.db, ask.user, item.id, data, ask.queue)
    when = long_day(data.expected_on)
    return done(ask, "order", item.id, "C'est écrit sur la commande.", attendue_le=when)


def line_named(labels: Sequence[str], words: str) -> int | None:
    """The line of an order the words name; None for none, or for several."""
    exact = [n for n, x in enumerate(labels) if normalize_name(x) == normalize_name(words)]
    wanted = " ".join(stems(said_words(words) or words))
    found = exact or [n for n, x in enumerate(labels) if wanted and matches(wanted, [x])]
    return found[0] if len(found) == 1 else None


def change_order(ask: Asker, args: arg.OrderStep) -> ToolOut:
    if args.step == "prepare":
        return _prepared(ask)
    if args.what is None:
        return asks("Quelle commande ?")
    item = one_of(ask, args.what, ["order"])
    if isinstance(item, ToolOut):
        return item
    order = crm_orders.one_order(ask.db, item.id)
    named = f"la commande {order.number or ''} à {order.supplier.name}".replace("  ", " ")
    amount = f"{euros(order.total_ht_cents)} HT"
    if args.step == "edit":
        return _terms(ask, item, order, args)
    if args.step == "sent":
        crm_order_files.ordered_other(ask.db, ask.user, item.id)
        return done(ask, "order", item.id, "Notée comme commandée autrement que par Pilao.")
    counts = _counted(ask, order, args)
    if isinstance(counts, ToolOut):
        return counts.model_copy(update={"cards": [card(item)]})
    if args.step == "correct":
        return _corrected(ask, item, counts)
    if args.step == "received" and counts:
        return _arrived(ask, item, named, order, counts)
    deeds = {
        "place": f"Je passe {named} ({amount}) ?",
        "received": f"Tout est arrivé pour {named} : j'ajoute le reste au stock ?",
        "close": f"Je clos {named} : le reste ne viendra pas ?",
        "cancel": f"J'annule {named} ({amount}) ?",
        "delete": f"Je supprime ce brouillon : {named} ({amount}) ?",
    }
    waits = sure(ask, item, deeds[args.step], args.step, order.total_ht_cents)
    if waits is not None:
        return waits
    if args.step == "place":
        placed = crm_orders.place(ask.db, ask.user, item.id, ask.queue)
        text = f"Commande passée : {placed.number}. Son bon de commande se prépare."
        return done(ask, "order", item.id, text, ensuite_possible="l'envoyer au fournisseur")
    if args.step == "received":
        left = {ln.id: Decimal(ln.quantity) - Decimal(ln.received_qty) for ln in order.lines}
        lines = [ReceiveLineIn(line_id=k, quantity=q) for k, q in left.items() if q > 0]
        if not lines:
            raise ApiError(409, "nothing_left", "Il ne reste rien à recevoir sur cette commande.")
        crm_orders.receive(ask.db, ask.user, item.id, ReceiveIn(lines=lines))
        return done(ask, "order", item.id, "Commande reçue en entier : le stock est à jour.")
    if args.step == "close":
        crm_orders.close(ask.db, ask.user, item.id)
        return done(ask, "order", item.id, "Commande close : le reste n'est plus attendu.")
    if args.step == "cancel":
        crm_orders.cancel(ask.db, ask.user, item.id)
        return done(ask, "order", item.id, "Commande annulée.")
    crm_orders.delete_draft(ask.db, ask.user, item.id)
    return ToolOut(ok=True, facts={"fait": "Brouillon supprimé."}, open="/crm/commandes")


def change_stock(ask: Asker, args: arg.StockChange) -> ToolOut:
    item = one_of(ask, args.what, ["product"])
    if isinstance(item, ToolOut):
        return item
    given = [n for n in (args.counted, args.added, args.removed) if n is not None]
    if len(given) != 1 or not heard(ask, given[0]):
        return asks("Quelle quantité, et est-ce ce qu'il y a, ce qui entre ou ce qui sort ?", item)
    if args.counted is not None:
        data = CountIn(quantity=args.counted, note=BY_VOICE)
        now, text = crm_stock.count(ask.db, ask.user, item.id, data), "Compté."
    else:
        signed = args.added if args.added is not None else -(args.removed or Decimal(0))
        change = AdjustIn(quantity=signed, note=BY_VOICE)
        now = crm_stock.adjust(ask.db, ask.user, item.id, change)
        text = "Ajouté au stock." if signed > 0 else "Sorti du stock."
    left = f"{quantity(now.stock_qty)} {now.unit}" if now.stock_qty is not None else None
    return done(ask, "product", item.id, text, en_stock=left)


def heard(ask: Asker, number: Decimal) -> bool:
    """A quantity is the person's own, in writing; aloud, there are no words to check."""
    return not ask.said or number == 0 or number_said(number, ask.said)


# ---------- the works, the contracts -------------------------------------------------------


_CONTRACT_STEPS: dict[str, tuple[ContractStatus, str]] = {
    "pause": ("paused", "Contrat en pause : ses passages à venir sont retirés."),
    "resume": ("active", "Contrat repris : ses passages sont replanifiés."),
    "stop": ("stopped", "Contrat arrêté."),
}
CONTRACTS_CLOSED = ToolOut(ok=False, facts={"probleme": "Ce compte ne change pas les contrats."})


def _delete_work(ask: Asker, item: SearchItemOut) -> ToolOut:
    """Made by mistake: the service refuses once someone worked there."""
    contract = item.kind == "contract"
    if contract and not ask.prices:
        return CONTRACTS_CLOSED
    name = "le contrat" if contract else "le chantier"
    question = f"Je supprime définitivement {name} « {item.title} » et ses passages prévus ?"
    waits = sure(ask, item, question, "delete", item.kind)
    if waits is not None:
        return waits
    if contract:
        crm_contracts.delete_contract(ask.db, ask.user, item.id)
        return ToolOut(ok=True, facts={"fait": "Contrat supprimé."}, open="/crm/contrats")
    crm_projects.delete_project(ask.db, ask.user, item.id)
    return ToolOut(ok=True, facts={"fait": "Chantier supprimé."}, open="/crm/chantiers")


def change_work(ask: Asker, args: arg.WorkStep) -> ToolOut:
    if args.step == "delete":
        named = one_of(ask, args.what, ["project", "contract"])
        return named if isinstance(named, ToolOut) else _delete_work(ask, named)
    kind: SearchKind = "project" if args.step in ("finish", "cancel", "reopen") else "contract"
    item = one_of(ask, args.what, [kind])
    if isinstance(item, ToolOut):
        return item
    if args.step == "reopen":
        crm_projects.reopen_project(ask.db, ask.user, item.id)
        return done(ask, kind, item.id, "Chantier rouvert, avec ses dates à venir.")
    if args.step == "finish":
        visits = crm_projects.one_project(ask.db, item.id).visits
        left = sum(v.status == "planned" for v in visits)
        if left:
            what = "le passage encore prévu" if left == 1 else f"les {left} passages encore prévus"
            question = f"Je termine le chantier « {item.title} » et j'annule {what} ?"
            waits = sure(ask, item, question, "finish", "project")
            if waits is not None:
                return waits
        crm_projects.finish_project(ask.db, ask.user, item.id)
        return done(ask, kind, item.id, "Chantier terminé.")
    if args.step == "cancel":
        question = f"J'annule le chantier « {item.title} » et ses passages prévus ?"
        waits = sure(ask, item, question, "cancel", "project")
        if waits is not None:
            return waits
        crm_projects.cancel_project(ask.db, ask.user, item.id)
        return done(ask, kind, item.id, "Chantier annulé.")
    if not ask.prices:
        return CONTRACTS_CLOSED
    if args.step == "stop":
        question = f"J'arrête le contrat « {item.title} » et je retire ses passages à venir ?"
        waits = sure(ask, item, question, "stop", "contract")
        if waits is not None:
            return waits
    status, text = _CONTRACT_STEPS[args.step]
    crm_contracts.set_status(ask.db, ask.user, item.id, status)
    return done(ask, kind, item.id, text)


def client_named(ask: Asker, words: str) -> CrmClient | ToolOut:
    item = one_of(ask, words, ["client"])
    if not isinstance(item, ToolOut):
        return ask.db.get_one(CrmClient, item.id)
    if not item.cards:  # nobody of that name: the client comes first
        item.facts["a_demander"] = (
            f"« {words} » n'est pas dans les clients : faut-il créer sa fiche d'abord ?"
        )
    return item


def new_project(ask: Asker, args: arg.NewProject) -> ToolOut:
    client = client_named(ask, args.client)
    if isinstance(client, ToolOut):
        return client
    if args.day is not None and (args.time is None or args.minutes is None):
        return asks("À quelle heure, et pour combien de temps ?")
    agents = agents_named(ask, args.agents)
    if isinstance(agents, ToolOut):
        return agents
    for running in crm_projects.list_projects(ask.db, client_id=client.id).items:
        same = normalize_name(running.title) == normalize_name(args.title)
        if same and running.status in ("planned", "in_progress"):
            return done(ask, "project", running.id, "Ce chantier existe déjà : rien n'est créé.")
    made = crm_projects.create_project(
        ask.db, ask.user, ProjectIn(client_id=client.id, title=args.title)
    )
    if args.day is None or args.time is None or args.minutes is None:
        return done(ask, "project", made.id, "Chantier créé : il reste à lui donner ses dates.")
    when = add_to(ask, "project", made.id, args.day, args.time, args.minutes, agents)
    return done(ask, "project", made.id, "Chantier créé.", passage=when.facts)


_YEARLY = {"month": 12, "quarter": 4, "year": 1}
_BILLED = {"month": "monthly", "quarter": "quarterly", "year": "yearly"}


def new_contract(ask: Asker, args: arg.NewContract) -> ToolOut:
    client = client_named(ask, args.client)
    if isinstance(client, ToolOut):
        return client
    missing = []
    if args.amount_euros is None or ask.told(args.amount_euros) is None or args.per is None:
        missing.append("quel montant HT, par mois ou par an ?")
    if args.start is None:
        missing.append("à partir de quel jour ?")
    if missing or args.amount_euros is None or args.per is None or args.start is None:
        return asks("Pour ce contrat : " + " ".join(missing))
    for known in crm_contracts.list_contracts(ask.db, ask.org.id, client_id=client.id).items:
        if known.status != "stopped" and normalize_name(known.title) == normalize_name(args.title):
            return done(ask, "contract", known.id, "Ce contrat existe déjà : rien n'est créé.")
    regular = args.times is not None and args.times_per is not None
    made = crm_contracts.create_contract(
        ask.db,
        ask.user,
        ContractIn(
            client_id=client.id,
            title=args.title,
            annual_price_cents=round_cents(args.amount_euros * 100) * _YEARLY[args.per],
            billing=_BILLED[args.per],
            starts_on=args.start,
            ends_on=args.end,
            frequency_count=args.times if regular else None,
            frequency_period=args.times_per if regular else None,
        ),
    )
    return done(
        ask,
        "contract",
        made.id,
        "Contrat créé.",
        montant_par_an=f"{euros(made.annual_price_cents)} HT",
        a_partir_du=long_day(args.start),
        reste_a_faire="son rythme (jours, heures, agents), sur sa page",
    )


# ---------- the team, the articles ---------------------------------------------------------


def new_agent(ask: Asker, args: arg.NewAgent) -> ToolOut:
    for known in crm_team.list_agents(ask.db):
        if normalize_name(known.name) == normalize_name(args.name):
            return done(ask, "agent", known.id, "Déjà dans l'équipe : rien n'est créé.")
    made = crm_team.create_agent(
        ask.db, ask.user, AgentIn(name=args.name, phone=args.phone, qualification=args.role)
    )
    return done(ask, "agent", made.id, "Ajouté à l'équipe.", telephone=made.phone)


def new_product(ask: Asker, args: arg.NewProduct) -> ToolOut:
    for known in crm_team.list_products(ask.db):
        if normalize_name(known.name) == normalize_name(args.name):
            return done(ask, "product", known.id, "Cet article existe déjà : rien n'est créé.")
    if args.unit is None:
        return asks(f"« {args.name} » : compté en quoi (litre, bidon, boîte, unité…) ?")
    cost = args.cost_euros if ask.prices and args.cost_euros is not None else None
    if cost is not None and ask.told(cost) is None:
        return asks(f"« {args.name} » : à quel prix d'achat ?")
    made = crm_team.create_product(
        ask.db,
        ask.user,
        ProductIn(
            name=args.name,
            unit=args.unit,
            cost_cents=round_cents((cost or Decimal(0)) * 100),
            stock_qty=args.quantity,
        ),
    )
    return done(ask, "product", made.id, "Article créé.")
