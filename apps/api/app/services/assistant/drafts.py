"""A quote or an invoice prepared by the assistant (ADR-069): with the company's own prices, as
a marked draft on the screen. A price is never guessed, nothing is sent from here;
what is missing is asked, all at once, and nothing is created meanwhile."""

import uuid
from collections.abc import Sequence
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any

from sqlalchemy import select

from app.core.errors import ApiError
from app.db.models import AuditLog, CrmContract, CrmInvoice, CrmProject, Quote
from app.domain.assistant import duration, euros, ref_of, said_words, unit_of
from app.domain.crm import matches, normalize_name
from app.domain.crm_billing import round_cents
from app.schemas.assistant import CardOut, ToolOut
from app.schemas.crm import CrmQuoteIn, CrmQuoteOut
from app.schemas.crm_billing import InvoiceIn, InvoiceLineIn, QuotePart, QuotePartIn
from app.schemas.crm_search import SearchItemOut, SearchKind
from app.schemas.pricing import ServiceOut
from app.schemas.quotes import AddedLineIn
from app.services import (
    credits,
    crm_contracts,
    crm_invoice_sources,
    crm_invoices,
    crm_projects,
    crm_quotes,
    pricing,
)
from app.services.assistant.arguments import DraftInvoice, DraftQuote, QuoteLine
from app.services.assistant.asker import Asker
from app.services.assistant.facts import INVOICE_STATES, invoice_facts, quote_facts, unit_price
from app.services.assistant.records import card, doubt, pick

NOTHING_SENT = "C'est un brouillon : rien n'est envoyé, il se relit et se corrige à l'écran."
_TWICE = timedelta(minutes=2)  # the same request again: heard twice, or the model repeats it
_BILLED: tuple[SearchKind, ...] = ("project", "quote", "contract")


def _ask(asked: str | list[str], **more: Any) -> ToolOut:
    return ToolOut(ok=False, facts={"a_demander": asked, **more})


def mark(ask: Asker, entity: str, entity_id: uuid.UUID, title: str) -> None:
    """The company's own journal keeps who asked for it, after the conversation is erased."""
    ask.db.add(
        AuditLog(
            org_id=ask.org.id,
            user_id=ask.user.id,
            action="assistant_draft",
            entity=entity,
            entity_id=entity_id,
            meta={"title": title},
        )
    )


# ---------- a quote ------------------------------------------------------------------------


def _service(line: QuoteLine, services: Sequence[ServiceOut]) -> list[ServiceOut]:
    """The services of « Ma liste de prix » the words name: the exact name, else each one that
    holds them all (in the unit said, when that settles it)."""
    words = normalize_name(line.service)
    exact = [s for s in services if normalize_name(s.name) == words]
    found = exact or [s for s in services if matches(said_words(line.service) or words, [s.name])]
    unit = unit_of(line.unit)
    return [s for s in found if s.unit == unit] or found


def priced_line(
    ask: Asker, line: QuoteLine, services: Sequence[ServiceOut]
) -> tuple[AddedLineIn | None, str | None]:
    """The line ready for the quote, or the question to ask about it."""
    said = f"« {line.service} »"
    found = _service(line, services)
    unit = unit_of(line.unit)
    if line.unit and unit is None:
        return None, f"{said} : dans quelle unité (heure, m², forfait, jour, passage…) ?"
    listed = found[0] if len(found) == 1 else None
    dictated = None if line.price_euros is None else round_cents(line.price_euros * 100)
    if ask.told(line.price_euros) is None:
        dictated = None
    if dictated is None:
        if not found:
            return None, f"{said} n'est pas dans « Ma liste de prix » : quel prix HT ?"
        if listed is None:
            choices = ", ".join(
                f"{s.name} ({unit_price(s.price_cents, s.unit)})" for s in found[:6]
            )
            return None, f"{said} : laquelle de ces prestations ? {choices}"
        if unit is not None and unit != listed.unit:
            price = unit_price(listed.price_cents, listed.unit)
            return None, f"« {listed.name} » est à {price} dans la liste : quelle quantité ?"
        if not listed.price_cents:
            return None, f"« {listed.name} » n'a pas de prix dans la liste : quel prix HT ?"
    unit = unit or (listed.unit if listed is not None else None)
    if unit is None:
        return None, f"{said} : ce prix est au forfait, ou par quelle unité ?"
    quantity = line.quantity
    if quantity is None:
        if unit != "forfait":
            return None, f"{said} : quelle quantité, en {unit} ?"
        quantity = Decimal(1)
    same = listed is not None and listed.unit == unit
    label = listed.name if listed is not None and same else line.service
    price_cents = dictated if dictated is not None else (listed.price_cents if listed else 0)
    return (
        AddedLineIn(
            label=label,
            unit=unit,
            quantity=quantity.quantize(Decimal("0.001")),
            price_cents=price_cents,
            cost_cents=listed.cost_cents if listed is not None and same else None,
        ),
        None,
    )


def _dictated(line: AddedLineIn, services: Sequence[ServiceOut]) -> bool:
    return not any(
        s.name == line.label and s.unit == line.unit and s.price_cents == line.price_cents
        for s in services
    )


def _same_quote(ask: Asker, client_id: uuid.UUID, lines: list[AddedLineIn]) -> Quote | None:
    """The draft just made for this person with the same lines."""
    recent = ask.db.scalars(
        select(Quote)
        .where(
            Quote.by_assistant.is_(True),
            Quote.created_by == ask.user.id,
            Quote.client_id == client_id,
            Quote.stage == "draft",
            Quote.created_at >= datetime.now(UTC) - _TWICE,
        )
        .order_by(Quote.created_at.desc())
    )
    wanted = [(x.label, x.unit, x.quantity, x.price_cents) for x in lines]
    for quote in recent:
        made = [
            (x["label"], x["unit"], Decimal(str(x["quantity"])), x["price_cents"])
            for x in quote.added_lines
        ]
        if made == wanted:
            return quote
    return None


def _ready(what: str, total_ht_cents: int | None) -> str:
    amount = f" : {euros(total_ht_cents)} HT" if total_ht_cents else ""
    return f"Le brouillon {'du devis' if what == 'devis' else 'de la facture'} est prêt{amount}, à relire."


def _quote_made(quote: CrmQuoteOut, checks: list[str]) -> ToolOut:
    detail = [f"Devis {quote.number}", "brouillon", quote.client_name or ""]
    if checks:
        detail.append("prix dicté : à vérifier")
    href = f"/crm/devis/{quote.id}"
    return ToolOut(
        ok=True,
        facts={"fait": _ready("devis", quote.total_ht_cents)}
        | quote_facts(quote)
        | {"brouillon": NOTHING_SENT}
        | ({"a_verifier": checks} if checks else {}),
        open=href,
        cards=[
            CardOut(
                kind="quote",
                id=quote.id,
                title=quote.title or f"Devis {quote.number}",
                detail=" · ".join(x for x in detail if x),
                href=href,
                draft=True,
            )
        ],
    )


def draft_quote(ask: Asker, args: DraftQuote) -> ToolOut:
    services = pricing.services_out(ask.db, ask.org.id)
    asked: list[str] = []
    lines: list[AddedLineIn] = []
    for said in args.lines:
        line, question = priced_line(ask, said, services)
        if line is not None:
            lines.append(line)
        if question is not None:
            asked.append(question)
    if not args.lines:
        asked.append("Quelles prestations, avec leur quantité ?")
    if args.client is None:
        return _ask(["Pour quel client ?", *asked])
    picked = pick(ask, args.client, ["client"])
    if picked.one is None:
        out = doubt(args.client, picked)
        return out.model_copy(
            update={"facts": out.facts | ({"a_demander_aussi": asked} if asked else {})}
        )
    if asked:
        return _ask(asked, client=picked.one.title)
    credits.lock_org(ask.db, ask.org.id)  # the same request twice at once waits here
    same = _same_quote(ask, picked.one.id, lines)
    checks = [
        f"{x.label} : prix dicté, {unit_price(x.price_cents, x.unit)}"
        for x in lines
        if _dictated(x, services)
    ]
    if same is not None:
        return _quote_made(crm_quotes.one_quote(ask.db, same.id), checks)
    title = args.title or ", ".join(dict.fromkeys(x.label for x in lines))
    data = CrmQuoteIn(client_id=picked.one.id, title=title[:300], lines=lines)
    made = crm_quotes.create_quote(ask.db, ask.user, data, ask.queue, by_assistant=True)
    mark(ask, "quote", made.id, title[:300])
    ask.db.commit()
    return _quote_made(made, checks)


# ---------- an invoice ---------------------------------------------------------------------


def _invoice_card(ask: Asker, invoice: CrmInvoice, already: bool = False) -> ToolOut:
    out = crm_invoices.one_invoice(ask.db, invoice.id)
    href = f"/crm/factures/{out.id}"
    unpriced = [f"{x.label} : aucun prix trouvé" for x in out.lines if x.flag == "no_price"]
    draft = out.status == "draft"
    facts = invoice_facts(out) | {"brouillon": NOTHING_SENT}
    if draft and not already:
        facts["fait"] = _ready("facture", out.total_ht_cents)
    if already:
        facts["deja_la"] = "Ce brouillon existait déjà : il est ouvert, aucun autre n'est créé."
    if unpriced:
        facts["a_verifier"] = unpriced
    detail = [out.number or "Facture", INVOICE_STATES[out.state], out.client_name]
    return ToolOut(
        ok=True,
        facts=facts,
        open=href,
        cards=[
            CardOut(
                kind="invoice",
                id=out.id,
                title=out.title,
                detail=" · ".join(x for x in detail if x),
                href=href,
                draft=draft,
            )
        ],
    )


def _made(ask: Asker, invoice: CrmInvoice) -> ToolOut:
    invoice.by_assistant = True
    mark(ask, "crm_invoice", invoice.id, invoice.title)
    ask.db.commit()
    return _invoice_card(ask, invoice)


def _pending(ask: Asker, **of: Any) -> CrmInvoice | None:
    """The draft this record has already: opened, never made twice."""
    query = select(CrmInvoice).filter_by(status="draft", **of)
    return ask.db.scalars(query.order_by(CrmInvoice.created_at.desc())).first()


def _billable(ask: Asker, item: SearchItemOut) -> bool:
    if item.kind == "quote":
        quote = ask.db.get(Quote, item.id)
        return quote is not None and quote.stage == "accepted"
    if item.kind == "contract":
        contract = ask.db.get(CrmContract, item.id)
        return contract is not None and contract.status != "stopped"
    project = ask.db.get(CrmProject, item.id)
    return project is not None and project.status != "cancelled"


def _of_quote(ask: Asker, quote_id: uuid.UUID, args: DraftInvoice) -> ToolOut:
    quote = crm_quotes.get_quote(ask.db, quote_id)
    if quote.stage != "accepted":
        raise ApiError(409, "not_accepted", crm_invoice_sources.NOT_ACCEPTED)
    pending = _pending(ask, quote_id=quote.id, kind="quote")
    if pending is not None:
        return _invoice_card(ask, pending, already=True)
    left = euros(crm_invoice_sources.quote_remaining(ask.db, quote))
    part: QuotePart | None = args.part
    if part is None:
        return _ask(
            "Un acompte, une situation (l'avancement en %), ou tout le reste ?",
            devis=quote.number,
            reste_a_facturer_ht=left,
        )
    share, euros_said = ask.told(args.percent), ask.told(args.amount_euros)
    percent = None if share is None else round(share * 100)
    amount = None if euros_said is None else round_cents(euros_said * 100)
    if part == "balance":
        percent = amount = None
    elif part == "progress":
        amount = None
        if percent is None:
            return _ask("À quel pourcentage d'avancement ?", reste_a_facturer_ht=left)
    elif percent is None and amount is None:
        return _ask("Un acompte de quel pourcentage, ou de quel montant HT ?", devis=quote.number)
    elif percent is not None:
        amount = None
    data = QuotePartIn(part=part, percent_bp=percent, amount_cents=amount)
    return _made(ask, crm_invoice_sources.quote_draft(ask.db, ask.user, quote, data))


def _of_project(ask: Asker, project_id: uuid.UUID, args: DraftInvoice) -> ToolOut:
    project = crm_projects.get_project(ask.db, project_id)
    basis = args.basis or ("quote" if args.part and project.quote_id else None)
    time = crm_invoice_sources.project_time(ask.db, project.id, None, None)
    if project.quote_id is None:
        basis = "time"
    if basis is None:
        quote = crm_quotes.get_quote(ask.db, project.quote_id)  # type: ignore[arg-type]
        return _ask(
            "Sur le devis, ou au temps passé ?",
            chantier=project.title,
            reste_a_facturer_sur_le_devis_ht=euros(
                crm_invoice_sources.quote_remaining(ask.db, quote)
            ),
            heures_pointees_pas_facturees=duration(time.minutes),
        )
    if basis == "quote" and project.quote_id is not None:
        return _of_quote(ask, project.quote_id, args)
    pending = _pending(ask, project_id=project.id, kind="project")
    if pending is not None:
        return _invoice_card(ask, pending, already=True)
    draft = crm_invoice_sources.project_draft(ask.db, ask.user, project, time.start, time.end)
    return _made(ask, draft)


def _of_contract(ask: Asker, contract_id: uuid.UUID) -> ToolOut:
    contract = crm_contracts.get_contract(ask.db, contract_id)
    pending = _pending(ask, contract_id=contract.id, kind="contract")
    if pending is not None:
        return _invoice_card(ask, pending, already=True)
    draft = crm_invoice_sources.contract_period_draft(ask.db, ask.user, contract.id, ask.today)
    return _made(ask, draft)


def _free(ask: Asker, args: DraftInvoice) -> ToolOut:
    """« Fais une facture de 300 € à Dupont »: neither a quote nor a contract behind it."""
    services = pricing.services_out(ask.db, ask.org.id)
    ready = [priced_line(ask, line, services) for line in args.lines]
    asked = [question for _, question in ready if question is not None]
    picked = pick(ask, args.what, ["client"])
    if picked.one is None:
        out = doubt(args.what, picked)
        more = {"a_demander_aussi": asked} if asked else {}
        return out.model_copy(update={"facts": out.facts | more})
    if asked:
        return _ask(asked, client=picked.one.title)
    lines = [
        InvoiceLineIn(label=x.label, unit=x.unit, quantity=x.quantity, price_cents=x.price_cents)
        for x, _ in ready
        if x is not None
    ]
    title = args.title or ", ".join(dict.fromkeys(x.label for x in lines))
    credits.lock_org(ask.db, ask.org.id)  # asked twice at once: the second sees the first's
    recent = ask.db.scalars(
        select(CrmInvoice).where(
            CrmInvoice.status == "draft",
            CrmInvoice.kind == "free",
            CrmInvoice.client_id == picked.one.id,
            CrmInvoice.by_assistant.is_(True),
            CrmInvoice.created_at >= datetime.now(UTC) - _TWICE,
        )
    )
    for draft in recent:
        if [(x["label"], x["price_cents"], x["quantity"]) for x in draft.lines] == [
            (x["label"], x["price_cents"], x["quantity"]) for x in (y.stored() for y in lines)
        ]:
            return _invoice_card(ask, draft, already=True)
    data = InvoiceIn(client_id=picked.one.id, title=title[:300], lines=lines)
    made = crm_invoices.create_invoice(ask.db, ask.user, data)
    return _made(ask, crm_invoices.get_invoice(ask.db, made.id))


def draft_invoice(ask: Asker, args: DraftInvoice) -> ToolOut:
    if args.lines:
        return _free(ask, args)
    picked = pick(ask, args.what, [args.kind] if args.kind else list(_BILLED))
    one = picked.one
    if one is None and picked.several:
        able = [i for i in picked.several if _billable(ask, i)]
        works = {ask.db.get_one(CrmProject, i.id).quote_id for i in able if i.kind == "project"}
        able = [i for i in able if i.id not in works]  # a work and its own quote: the work
        one = able[0] if len(able) == 1 else None
    if one is None:
        return doubt(args.what, picked)
    credits.lock_org(ask.db, ask.org.id)  # asked twice at once: the second sees the first's draft
    if one.kind == "project":
        out = _of_project(ask, one.id, args)
    elif one.kind == "quote":
        out = _of_quote(ask, one.id, args)
    else:
        out = _of_contract(ask, one.id)
    if out.ok:
        return out
    # a question about this record: its reference comes back with the answer
    return out.model_copy(
        update={"facts": out.facts | {"fiche": ref_of(one.id)}, "cards": [card(one)]}
    )
