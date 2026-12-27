"""The essentials of a record, ready to say: amounts, dates and states in French. What an
account may not see is left out here, on the server: the model never has it."""

from collections.abc import Callable
from datetime import datetime
from decimal import Decimal
from typing import Any

from sqlalchemy.orm import Session

from app.db.models import Bid, CrmAgent, CrmProduct
from app.domain.assistant import duration, euros, long_day, percent
from app.schemas.crm import ContractOut, CrmQuoteOut
from app.schemas.crm_billing import InvoiceOut
from app.schemas.crm_execution import VisitOut
from app.schemas.crm_logistics import SupplierOut
from app.schemas.crm_search import SearchItemOut, SearchKind
from app.schemas.quote_page import ClientAnswerOut
from app.services import (
    credits,
    crm_clients,
    crm_contracts,
    crm_follow_up,
    crm_invoices,
    crm_orders,
    crm_projects,
    crm_quotes,
    crm_suppliers,
    crm_visits,
)
from app.services.assistant.asker import PRICED, Asker
from app.services.crm_clients import CONTRACT_NAMES, STAGE_NAMES
from app.services.crm_search import ORDER_NAMES, PROJECT_NAMES
from app.services.documents import PARIS

Facts = dict[str, Any]
LINES = 10  # lines of a document given to the model: the screen has them all
INVOICE_STATES = {
    "draft": "brouillon",
    "issued": "émise",
    "sent": "envoyée",
    "partly_paid": "payée en partie",
    "paid": "payée",
    "cancelled": "annulée",
}
VISIT_STATES = {
    "upcoming": "prévu",
    "in_progress": "en cours",
    "done": "fait",
    "late": "en retard, pas encore pointé",
    "cancelled": "annulé",
}
_RHYTHM = {"week": "semaine", "month": "mois", "year": "an"}
_PER = {
    "heure": "l'heure",
    "jour": "par jour",
    "forfait": "au forfait",
    "passage": "par passage",
    "mois": "par mois",
    "m²": "le m²",
    "m³": "le m³",
    "ml": "le mètre linéaire",
    "u": "l'unité",
}


def said(**facts: Any) -> Facts:
    """The facts that exist: an empty one is not a fact (the model would fill it)."""
    return {k: v for k, v in facts.items() if v is not None and v != "" and v != []}


def credits_spent(ask: Asker, action: str, times: int = 1, spent: bool = True) -> str:
    """« 1 crédit utilisé, il en reste 41 »; not spent yet, only the price."""
    count = credits.price(ask.db, action) * times
    word = f"{count} crédit{'s' if count > 1 else ''}"
    if not spent:
        return word
    left = credits.org_balance(ask.db, ask.org).total
    return f"{word} utilisé{'s' if count > 1 else ''}, il en reste {left}"


def quantity(value: object) -> str:
    """« 12.00 » is « 12 », « 2.50 » is « 2,5 »."""
    return format(Decimal(str(value)).normalize(), "f").replace(".", ",")


def unit_price(cents: int, unit: str) -> str:
    """« 2,50 € le m² », « 28,00 € l'heure », « 5,00 € par boîte »."""
    return f"{euros(cents)} {_PER.get(unit, 'par ' + unit)}"


def line_said(label: str, count: object, unit: str, cents: int, option: bool = False) -> str:
    alone = unit == "forfait" and Decimal(str(count)) == 1
    values = f"{euros(cents)} au forfait" if alone else f"{quantity(count)} {unit} à {euros(cents)}"
    return f"{label} : {values}" + (", en option" if option else "")


def _hour(at: datetime | None) -> str | None:
    return at.astimezone(PARIS).strftime("%H:%M") if at else None


def moment(at: datetime | None) -> str | None:
    return f"{long_day(at.astimezone(PARIS).date())} à {_hour(at)}" if at else None


def _day_of(at: datetime | None) -> str | None:
    return long_day(at.astimezone(PARIS).date()) if at else None


# ---------- one record ---------------------------------------------------------------------


def _answered(client: ClientAnswerOut) -> str | None:
    """What the client did from the link of the quote (ADR-093)."""
    day = _day_of(client.answered_at)
    if client.answer == "accepted":
        old = "" if client.this_version else " (une version précédente du devis)"
        return f"signé par {client.signer_name} le {day}{old}"
    if client.answer == "refused":
        return f"refusé le {day}" + (f" : « {client.comment} »" if client.comment else "")
    return None


def quote_facts(q: CrmQuoteOut) -> Facts:
    return said(
        numero=q.number,
        objet=q.title,
        client=q.client_name,
        etat=STAGE_NAMES.get(q.stage, q.stage),
        montant_ht=euros(q.total_ht_cents),
        montant_ttc=euros(q.total_ttc_cents),
        options_ht=euros(q.options_total_cents) if q.options_total_cents else None,
        marge=percent(q.margin_bp),
        envoye_le=_day_of(q.sent_at),
        valable_jusqu_au=long_day(q.valid_until),
        lignes=[
            line_said(x.label, x.quantity, x.unit, x.price_cents, x.option)
            for x in q.added_lines[:LINES]
        ],
        nombre_de_lignes=len(q.added_lines) or None,
        reponse_en_ligne=_answered(q.client) if q.client else None,
        questions_du_client=[
            x.text for x in (q.client.questions if q.client else []) if x.answered_at is None
        ],
        prepare_par_l_assistant=True if q.by_assistant and q.stage == "draft" else None,
    )


def invoice_facts(i: InvoiceOut) -> Facts:
    return said(
        numero=i.number,
        type="avoir" if i.kind == "credit" else None,
        objet=i.title,
        client=i.client_name,
        etat=INVOICE_STATES.get(i.state, i.state),
        en_retard=True if i.late else None,
        montant_ht=euros(i.total_ht_cents),
        montant_ttc=euros(i.total_ttc_cents),
        reste_a_encaisser=euros(i.remaining_cents) if i.status == "issued" else None,
        emise_le=long_day(i.issued_on),
        echeance=long_day(i.due_on),
        periode=(
            f"du {long_day(i.period_start)} au {long_day(i.period_end)}" if i.period_start else None
        ),
        lignes=[line_said(x.label, x.quantity, x.unit, x.price_cents) for x in i.lines[:LINES]],
        lignes_sans_prix=[x.label for x in i.lines if x.flag == "no_price"],
        il_manque_pour_l_emettre=[m.label for m in i.missing],
        prepare_par_l_assistant=True if i.by_assistant and i.status == "draft" else None,
    )


def _rhythm(k: ContractOut) -> str | None:
    if not k.frequency_count or not k.frequency_period:
        return k.frequency_note
    often = f"{k.frequency_count} fois par {_RHYTHM[k.frequency_period]}"
    return f"{often}, {k.frequency_note}" if k.frequency_note else often


def contract_facts(db: Session, k: ContractOut, prices: bool) -> Facts:
    margin = crm_follow_up.contract_follow_up(db, k.id).margin_bp if prices else None
    return said(
        numero=k.number,
        objet=k.title,
        client=k.client_name,
        adresse=k.site_name,
        etat=CONTRACT_NAMES.get(k.status, k.status),
        rythme=_rhythm(k),
        prix_annuel_ht=euros(k.annual_price_cents) if prices else None,
        marge_reelle=percent(margin),
        debut=long_day(k.starts_on),
        fin=long_day(k.term_end),
        tacite_reconduction="oui" if k.tacit_renewal else "non",
        resiliation_possible_jusqu_au=long_day(k.notice_deadline),
        passages_faits_cette_annee=k.visits_year_done,
        passages_prevus_cette_annee=k.visits_year_planned,
    )


def _project(ask: Asker, item: SearchItemOut) -> Facts:
    p = crm_projects.one_project(ask.db, item.id)
    figures = crm_follow_up.project_figures(ask.db, item.id) if ask.prices else None
    return said(
        objet=p.title,
        client=p.client_name,
        adresse=p.site_name,
        etat=PROJECT_NAMES.get(p.status, p.status),
        prochain_passage=long_day(p.next_day),
        passages=sum(v.status != "cancelled" for v in p.visits),
        heures_pointees=duration(p.worked_minutes),
        montant_vendu_ht=euros(figures.amount_ht_cents) if figures else None,
        cout_reel=euros(figures.cost_cents) if figures else None,
        marge_reelle=percent(figures.margin_bp) if figures else None,
        notes=p.notes,
    )


def _order(ask: Asker, item: SearchItemOut) -> Facts:
    o = crm_orders.one_order(ask.db, item.id)
    return said(
        numero=o.number,
        fournisseur=o.supplier.name,
        etat=ORDER_NAMES.get(o.status, o.status),
        en_retard=True if o.late else None,
        commandee_le=long_day(o.ordered_on),
        attendue_le=long_day(o.expected_on),
        montant_ht=euros(o.total_ht_cents),
        lignes=[line_said(x.label, x.quantity, x.unit, x.unit_cost_cents) for x in o.lines[:LINES]],
    )


def _client(ask: Asker, item: SearchItemOut) -> Facts:
    c = crm_clients.client_out(ask.db, crm_clients.get_client(ask.db, item.id))
    closed = set() if ask.prices else PRICED
    # its notes stay on its page: they are written for the office, not to be said aloud
    recent = [h for h in c.history if h.kind != "note" and h.kind not in closed]
    address = " ".join(x for x in (c.address_line, c.postal_code, c.city) if x)
    return said(
        nom=c.name,
        adresse=address,
        telephone=c.phone,
        email=c.email,
        contacts=[
            " · ".join(x for x in (p.name, p.role, p.phone, p.email) if x) for p in c.contacts[:5]
        ],
        adresses_d_intervention=[s.name for s in c.sites[:LINES]],
        derniers_echanges=[f"{h.title} ({h.detail})" for h in recent[:5]],
    )


def _bid(ask: Asker, item: SearchItemOut) -> Facts:
    from app.services.assistant import dossier  # it says its facts with this module

    return dossier.essentials(ask, ask.db.get_one(Bid, item.id))


def _agent(ask: Asker, item: SearchItemOut) -> Facts:
    a = ask.db.get_one(CrmAgent, item.id)
    today = crm_visits.list_visits(ask.db, ask.today, ask.today, agent_id=a.id)
    return said(
        nom=a.name,
        qualification=a.qualification,
        telephone=a.phone,
        passages_aujourd_hui=[visit_facts(v) for v in today],
    )


def _product(ask: Asker, item: SearchItemOut) -> Facts:
    p = ask.db.get_one(CrmProduct, item.id)
    return said(
        article=p.name,
        en_stock=f"{quantity(p.stock_qty)} {p.unit}" if p.kind == "product" else None,
        seuil_d_alerte=quantity(p.alert_qty) if p.alert_qty is not None else None,
        rangement=p.storage,
        cout_ht=unit_price(p.cost_cents, p.unit) if ask.prices and p.cost_cents else None,
    )


def supplier_facts(s: SupplierOut) -> Facts:
    return said(
        nom=s.name,
        contact=s.contact_name,
        telephone=s.phone,
        email=s.email,
        delai_de_livraison=f"{s.delay_days} jours" if s.delay_days is not None else None,
        note=s.note,
        commandes=s.orders or None,
    )


def _supplier(ask: Asker, item: SearchItemOut) -> Facts:
    supplier = crm_suppliers.get_supplier(ask.db, item.id)
    return supplier_facts(crm_suppliers.one_supplier(ask.db, supplier))


def _read_quote(ask: Asker, item: SearchItemOut) -> Facts:
    return quote_facts(crm_quotes.one_quote(ask.db, item.id))


def _read_invoice(ask: Asker, item: SearchItemOut) -> Facts:
    return invoice_facts(crm_invoices.one_invoice(ask.db, item.id))


def _read_contract(ask: Asker, item: SearchItemOut) -> Facts:
    return contract_facts(ask.db, crm_contracts.one_contract(ask.db, item.id), ask.prices)


_READ: dict[SearchKind, Callable[[Asker, SearchItemOut], Facts]] = {
    "client": _client,
    "contract": _read_contract,
    "project": _project,
    "quote": _read_quote,
    "invoice": _read_invoice,
    "order": _order,
    "bid": _bid,
    "agent": _agent,
    "product": _product,
    "supplier": _supplier,
}


def facts_of(ask: Asker, item: SearchItemOut) -> Facts:
    return _READ[item.kind](ask, item)


# ---------- a visit ------------------------------------------------------------------------


def visit_facts(v: VisitOut) -> Facts:
    return said(
        jour=long_day(v.day),
        heure=v.start_time.strftime("%H:%M"),
        duree=duration(v.duration_minutes),
        client=v.client_name,
        quoi=v.title,
        adresse=v.address,
        agents=[a.name for a in v.agents],
        etat=VISIT_STATES.get(v.state, v.state),
    )
