"""What the model may ask Pilao for, in writing or aloud. A tool the account has no right to is
neither declared to the model nor run when it is called all the same."""

import logging
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any
from urllib.parse import urlencode

from pydantic import BaseModel, ValidationError
from sqlalchemy import select

from app.core.errors import ApiError
from app.db.models import Bid
from app.domain.assistant import duration, euros, long_day, long_month, percent, said_words
from app.domain.crm import matches, within
from app.modules import has_module
from app.schemas.assistant import CardOut, ToolDeclarationOut, ToolOut
from app.schemas.crm_search import SearchItemOut, SearchKind
from app.services import (
    crm_clients,
    crm_contracts,
    crm_dashboard,
    crm_invoices,
    crm_orders,
    crm_payroll,
    crm_projects,
    crm_quotes,
    crm_stats,
    crm_stock,
    crm_suppliers,
    crm_visits,
    dashboard,
    pricing,
)
from app.services.assistant import (
    archives,
    brief,
    clients,
    comments,
    company,
    company_admin,
    company_details,
    crm_acts,
    crm_details,
    dossier,
    drafts,
    files,
    filling,
    joined,
    journal,
    line_changes,
    memoir_acts,
    notes,
    place_files,
    price_acts,
    profile_files,
    quote_files,
    reminders,
    request_acts,
    sending,
    supplies,
    tender_acts,
    tender_details,
    visits,
    web,
    word_forms,
)
from app.services.assistant import arguments as arg
from app.services.assistant import draft_details as draft_details_svc
from app.services.assistant.asker import Asker
from app.services.assistant.facts import (
    INVOICE_STATES,
    facts_of,
    quantity,
    said,
    supplier_facts,
    unit_price,
    visit_facts,
)
from app.services.assistant.records import (
    NAMES,
    Picked,
    card,
    doubt,
    one_of,
    pick,
    refused,
)
from app.services.crm_clients import BID_NAMES, CONTRACT_NAMES, STAGE_NAMES
from app.services.crm_search import CLIENT_KINDS, ORDER_NAMES, PROJECT_NAMES, by_kind
from app.services.documents import PARIS

logger = logging.getLogger("pilao.assistant")
ROWS = 10  # of a list, for the model: the screen has them all
VISITS = 15
FAILED = "Pilao n'a pas pu faire cette recherche."


def _address(path: str, **query: str | None) -> str:
    kept = {k: v for k, v in query.items() if v}
    return f"{path}?{urlencode(kept)}" if kept else path


# ---------- one record ---------------------------------------------------------------------


def _picked(ask: Asker, what: str, kind: SearchKind | None) -> Picked | ToolOut:
    if kind is not None and kind not in ask.kinds:
        return refused("Ce compte n'a pas accès à ces fiches.")
    return pick(ask, what, [kind] if kind else ask.kinds)


def _named(ask: Asker, args: arg.Record) -> SearchItemOut | ToolOut:
    picked = _picked(ask, args.what, args.kind)
    return picked if isinstance(picked, ToolOut) else picked.one or doubt(args.what, picked)


def _told(ask: Asker, item: SearchItemOut) -> ToolOut:
    kind = {"fiche": NAMES[item.kind]}
    return ToolOut(ok=True, facts=kind | facts_of(ask, item), cards=[card(item)])


def find(ask: Asker, args: arg.RecordToOpen) -> ToolOut:
    """« ouvre le devis » is its PDF; its page, to change it (ADR-092); « le devis signé », the
    copy its client signed."""
    if files.wants_signed(ask, args):
        return files.signed_quote(ask, args.what)
    item = _named(ask, args)
    if isinstance(item, ToolOut):
        return item
    out = _told(ask, item)
    if args.page or item.kind not in files.PRICED:
        return out.model_copy(update={"open": item.href})
    shown = files.opened(ask, item)
    return out.model_copy(update={"open": shown.open, "facts": out.facts | shown.facts})


def read(ask: Asker, args: arg.Record) -> ToolOut:
    item = _named(ask, args)
    return item if isinstance(item, ToolOut) else _told(ask, item)


# ---------- a list -------------------------------------------------------------------------


@dataclass(frozen=True)
class _List:
    """The states of a kind of record, as (the screen's filter, its name), and its screen."""

    path: str
    states: dict[str, tuple[str, str]]
    every: str | None = None  # its tab with every line, when it opens on those under way


# the tabs of the page « Dossiers »: the other states are over
_BID_TABS = {"to_review": "en-cours", "in_progress": "en-cours", "submitted": "deposes"}
_LISTS: dict[str, _List] = {
    "quote": _List(
        "/crm/devis",
        {
            "draft": ("brouillons", "brouillon"),
            "sent": ("envoyes", "envoyé, sans réponse"),
            "accepted": ("acceptes", "accepté"),
            "lost": ("perdus", "perdu"),
        },
        "tous",
    ),
    "invoice": _List(
        "/crm/factures",
        {
            "draft": ("brouillons", "brouillon"),
            "to_collect": ("a-encaisser", "à encaisser"),
            "late": ("en-retard", "en retard"),
            "paid": ("payees", "payée"),
        },
        "toutes",
    ),
    "contract": _List(
        "/crm/contrats",
        {
            "active": ("actifs", "actif"),
            "paused": ("en-pause", "en pause"),
            "stopped": ("arretes", "arrêté"),
        },
        "tous",
    ),
    "project": _List(
        "/crm/chantiers",
        {
            "planned": ("en-cours", "à venir"),
            "in_progress": ("en-cours", "en cours"),
            "done": ("termines", "terminé"),
            "cancelled": ("annules", "annulé"),
        },
        "tous",
    ),
    "order": _List(
        "/crm/commandes",
        {
            "draft": ("brouillons", "brouillon"),
            "ordered": ("commandees", "commandée"),
            "partial": ("livrees-en-partie", "reçue en partie"),
            "received": ("livrees", "reçue"),
            "cancelled": ("annulees", "annulée"),
        },
        "toutes",
    ),
    "client": _List(
        "/crm/clients",
        {
            "company": ("entreprises", "entreprise"),
            "public": ("publics", "acheteur public"),
            "individual": ("particuliers", "particulier"),
        },
    ),
    "bid": _List(
        "/dossiers",
        {k: (_BID_TABS.get(k, "termines"), name) for k, name in BID_NAMES.items()}
        | {"archived": ("archives", "archivé")},
    ),
    "supplier": _List(supplies.SCREEN, {}),
}


@dataclass(frozen=True)
class _Row:
    card: CardOut
    facts: dict[str, Any]


def _row(kind: str, row_id: Any, title: str, detail: str, **facts: Any) -> _Row:
    href = f"{_LISTS[kind].path}/{row_id}"
    shown = CardOut(kind=kind, id=row_id, title=title, detail=detail, href=href)
    return _Row(shown, said(ref=f"r-{row_id.hex[:8]}", **facts))


def _quotes(ask: Asker, a: arg.Listing, q: str | None) -> tuple[list[_Row], dict[str, Any]]:
    items = crm_quotes.list_quotes(ask.db, ask.org.id, a.state, None, q, a.start, a.end).items
    rows = [
        _row(
            "quote",
            i.id,
            i.title or f"Devis {i.number}",
            f"Devis {i.number} · {STAGE_NAMES[i.stage]} · {i.client_name or ''}".rstrip(" ·"),
            numero=i.number,
            objet=i.title,
            client=i.client_name,
            etat=STAGE_NAMES[i.stage],
            montant_ht=euros(i.total_ht_cents),
        )
        for i in items
    ]
    return rows, {"total_ht": euros(sum(i.total_ht_cents or 0 for i in items))}


def _invoices(ask: Asker, a: arg.Listing, q: str | None) -> tuple[list[_Row], dict[str, Any]]:
    state: Any = a.state or "all"
    items = crm_invoices.list_invoices(ask.db, state, q, start=a.start, end=a.end).items
    rows = [
        _row(
            "invoice",
            i.id,
            i.title,
            " · ".join(x for x in (i.number, INVOICE_STATES[i.state], i.client_name) if x),
            numero=i.number,
            objet=i.title,
            client=i.client_name,
            etat="en retard" if i.late else INVOICE_STATES[i.state],
            montant_ttc=euros(i.total_ttc_cents),
            reste_a_encaisser=euros(i.remaining_cents) if i.remaining_cents else None,
            echeance=long_day(i.due_on),
        )
        for i in items
    ]
    live = [i for i in items if i.state != "cancelled"]
    return rows, {
        "total_ht": euros(sum(i.total_ht_cents for i in live)),
        "total_reste_a_encaisser_ttc": euros(sum(i.remaining_cents for i in live)),
    }


def _contracts(ask: Asker, a: arg.Listing, q: str | None) -> tuple[list[_Row], dict[str, Any]]:
    items = crm_contracts.list_contracts(ask.db, ask.org.id, a.state, None, q).items
    rows = [
        _row(
            "contract",
            i.id,
            i.title,
            f"Contrat {i.number} · {CONTRACT_NAMES[i.status]} · {i.client_name}",
            numero=i.number,
            objet=i.title,
            client=i.client_name,
            etat=CONTRACT_NAMES[i.status],
            prix_annuel_ht=euros(i.annual_price_cents) if ask.prices else None,
            fin=long_day(i.term_end),
        )
        for i in items
    ]
    total = sum(i.annual_price_cents for i in items)
    return rows, said(total_annuel_ht=euros(total) if ask.prices else None)


def _projects(ask: Asker, a: arg.Listing, q: str | None) -> tuple[list[_Row], dict[str, Any]]:
    state: Any = a.state
    rows = [
        _row(
            "project",
            i.id,
            i.title,
            f"Chantier · {PROJECT_NAMES[i.status]} · {i.client_name}",
            objet=i.title,
            client=i.client_name,
            etat=PROJECT_NAMES[i.status],
            prochain_passage=long_day(i.next_day),
        )
        for i in crm_projects.list_projects(ask.db, state, None, q, a.start, a.end).items
    ]
    return rows, {}


def _orders(ask: Asker, a: arg.Listing, q: str | None) -> tuple[list[_Row], dict[str, Any]]:
    items = crm_orders.list_orders(ask.db, a.state, ask.today, q, a.start, a.end)
    rows = [
        _row(
            "order",
            i.id,
            f"Commande {i.number or ''}".strip(),
            f"{i.supplier.name} · {ORDER_NAMES[i.status]}",
            numero=i.number,
            fournisseur=i.supplier.name,
            etat=ORDER_NAMES[i.status],
            en_retard=True if i.late else None,
            montant_ht=euros(i.total_ht_cents),
            attendue_le=long_day(i.expected_on),
        )
        for i in items
    ]
    return rows, {"total_ht": euros(sum(i.total_ht_cents for i in items))}


def _clients(ask: Asker, a: arg.Listing, q: str | None) -> tuple[list[_Row], dict[str, Any]]:
    rows = [
        _row(
            "client",
            i.id,
            i.name,
            " · ".join(x for x in (CLIENT_KINDS[i.kind], i.city) if x),
            nom=i.name,
            ville=i.city,
            telephone=i.phone,
            contrats_actifs=i.active_contracts or None,
            a_encaisser_ttc=(
                euros(i.to_collect_ttc_cents) if ask.prices and i.to_collect_ttc_cents else None
            ),
        )
        for i in crm_clients.list_clients(ask.db, ask.org.id, a.state, False, q)
    ]
    return rows, {}


def _bids(ask: Asker, a: arg.Listing, q: str | None) -> tuple[list[_Row], dict[str, Any]]:
    query = select(Bid).order_by(Bid.deadline_at.asc().nulls_last(), Bid.created_at.desc())
    archived = a.state == "archived"
    query = query.where(Bid.archived_at.is_not(None) if archived else Bid.archived_at.is_(None))
    if a.state and not archived:
        query = query.where(Bid.status == a.state)
    rows = []
    for b in ask.db.scalars(query):
        due = b.deadline_at.astimezone(PARIS).date() if b.deadline_at else None
        if not matches(q, [b.title, b.buyer_name, b.reference]) or not within(due, a.start, a.end):
            continue
        word = "Consultation" if b.kind == "consultation" else "Appel d'offres"
        rows.append(
            _row(
                "bid",
                b.id,
                b.title,
                " · ".join(x for x in (word, BID_NAMES[b.status], b.buyer_name) if x),
                type=word.lower(),
                objet=b.title,
                acheteur=b.buyer_name,
                etat=BID_NAMES[b.status],
                date_limite=long_day(due),
            )
        )
    return rows, {}


def _suppliers(ask: Asker, _: arg.Listing, q: str | None) -> tuple[list[_Row], dict[str, Any]]:
    known = {s.id: s for s in crm_suppliers.list_suppliers(ask.db, False)}
    return [
        _Row(card(i), said(ref=f"r-{i.id.hex[:8]}", **supplier_facts(known[i.id])))
        for i in by_kind(ask.db, "supplier", q or "")
    ], {}


_ROWS: dict[str, Callable[..., tuple[list[_Row], dict[str, Any]]]] = {
    "quote": _quotes,
    "invoice": _invoices,
    "contract": _contracts,
    "project": _projects,
    "order": _orders,
    "client": _clients,
    "bid": _bids,
    "supplier": _suppliers,
}
_WHOLE = frozenset({"supplier"})  # its page keeps no filter in its address
# the lists whose rows have a date: the others would give everything for « ce mois-ci »
_DATED = frozenset({"quote", "invoice", "project", "order", "bid"})


def list_records(ask: Asker, args: arg.Listing) -> ToolOut:
    if args.kind not in ask.kinds:
        return refused("Ce compte n'a pas accès à ces fiches.")
    known = _LISTS[args.kind]
    if args.state is not None and args.state not in known.states:
        choices = {k: name for k, (_, name) in known.states.items()}
        return refused("Cet état n'existe pas pour ces fiches.", etats=choices)
    if args.kind not in _DATED and (args.start or args.end):
        return refused("Cette liste ne se filtre pas par date.")
    if args.start and args.end and args.end < args.start:
        return refused("La fin de la période est avant son début.")
    words = said_words(args.words) if args.words else None
    rows, totals = _ROWS[args.kind](ask, args, words)
    shown = rows[:ROWS]
    if args.kind in _WHOLE:
        href = known.path
    else:
        href = _address(
            known.path,
            filtre=known.states[args.state][0] if args.state else known.every,
            q=words,
            # the page « Dossiers » has no dates to choose
            du=args.start.isoformat() if args.start and args.kind != "bid" else None,
            au=args.end.isoformat() if args.end and args.kind != "bid" else None,
        )
    return ToolOut(
        ok=True,
        facts={
            "nombre": len(rows),
            **(totals if rows else {}),
            "fiches": [r.facts for r in shown],
            **({"non_montrees": len(rows) - len(shown)} if len(rows) > len(shown) else {}),
        },
        open=href,
        cards=[r.card for r in shown],
    )


# ---------- the planning, the hours, the day ------------------------------------------------


def _person(ask: Asker, name: str | None) -> SearchItemOut | ToolOut | None:
    return None if name is None else one_of(ask, name, ["agent"])


def planning(ask: Asker, args: arg.Planning) -> ToolOut:
    person = _person(ask, args.person)
    if isinstance(person, ToolOut):
        return person
    start = args.start or args.end or ask.today
    end = args.end or start
    visits = crm_visits.list_visits(ask.db, start, end, agent_id=person.id if person else None)
    live = [v for v in visits if v.state != "cancelled"]
    monday = start if (start, end) != (ask.today, ask.today) or person else None
    href = _address(
        "/crm/planning",
        vue="semaine" if monday else None,
        semaine=monday.isoformat() if monday else None,
        agent=str(person.id) if person else None,
    )
    facts = said(
        du=long_day(start),
        au=long_day(end) if end != start else None,
        agent=person.title if person else None,
        nombre=len(live),
        faits=sum(v.state == "done" for v in live),
        annules=len(visits) - len(live) or None,
        duree_prevue=duration(sum(v.duration_minutes for v in live)),
        sans_agent=sum(not v.agents for v in live) or None,
        passages=[visit_facts(v) for v in live[:VISITS]],
        non_montres=max(len(live) - VISITS, 0) or None,
    )
    return ToolOut(ok=True, facts=facts, open=href)


def hours(ask: Asker, args: arg.Hours) -> ToolOut:
    person = _person(ask, args.person)
    if isinstance(person, ToolOut):
        return person
    month = args.month or ask.today.strftime("%Y-%m")
    agents = crm_payroll.build(ask.db, ask.org.id, month).agents
    if person is not None:
        agents = [a for a in agents if a.agent_id == person.id]
    rows = [
        said(
            agent=a.name,
            heures=duration(a.minutes),
            dont_nuit=duration(a.night_minutes) if a.night_minutes else None,
            dont_dimanche=duration(a.sunday_minutes) if a.sunday_minutes else None,
            dont_jours_feries=duration(a.holiday_minutes) if a.holiday_minutes else None,
            jours=a.days,
            pointages_a_corriger=a.to_fix or None,
            cout=euros(a.cost_cents) if ask.prices else None,
        )
        for a in agents
    ]
    facts = {
        "mois": long_month(month),
        "total": duration(sum(a.minutes for a in agents)),
        "agents": rows,
    }
    return ToolOut(ok=True, facts=facts, open="/crm/equipe?onglet=heures")


def to_do(ask: Asker, _: arg.Nothing) -> ToolOut:
    """What waits on both sides: the tenders and their papers, then the CRM; beside them, the
    person's reminders, the visits of the day and the new notices."""
    now = datetime.now(UTC)
    tenders = dashboard.build(ask.db, ask.org).actions if ask.bids else []
    crm = crm_dashboard.build(ask.db, ask.org, now, ask.prices).todo if ask.crm else []
    told = [said(quoi=a.title, detail=a.detail) for a in tenders[:ROWS]]
    return ToolOut(
        ok=True,
        facts={
            "nombre": len(tenders) + len(crm),
            "a_traiter": told + [{"quoi": t.title, "detail": t.detail} for t in crm[:ROWS]],
            **brief.beside(ask, now),
        },
        open="/crm" if crm or not ask.bids else "/tableau-de-bord",
        cards=[
            CardOut(kind=t.kind, id=t.id, title=t.title, detail=t.detail, href=t.href)
            for t in crm[:ROWS]
        ],
    )


# ---------- the figures, the stock, the prices ----------------------------------------------


def figures(ask: Asker, args: arg.Year) -> ToolOut:
    year = args.year or ask.today.year
    stats = crm_stats.build(ask.db, ask.org.id, year, ask.today)
    f = stats.figures
    month = next((m for m in stats.months if m.month == ask.today.month), None)
    this_month = (
        month.contracts_cents + month.quotes_cents + month.free_cents
        if month is not None and year == ask.today.year
        else None
    )
    money = crm_invoices.list_invoices(ask.db).stats
    return ToolOut(
        ok=True,
        facts=said(
            annee=year,
            chiffre_affaires_ht=euros(f.revenue_ht_cents),
            chiffre_affaires_du_mois_ht=euros(this_month),
            encaisse_ttc=euros(f.collected_cents),
            cout_reel_ht=euros(f.cost_cents),
            marge_reelle=percent(f.margin_bp),
            un_cout_manque=True if f.costs_missing else None,
            reste_a_encaisser_ttc=euros(money.to_collect_ttc_cents),
            dont_en_retard_ttc=euros(money.late_ttc_cents),
            devis_gagnes_ht=euros(stats.quotes.won_ht_cents),
            taux_de_reussite=percent(stats.quotes.success_rate_bp),
            contrats_par_an_ht=euros(stats.contracts.recurring_yearly_cents),
            meilleurs_clients=[
                {"client": x.name, "chiffre_affaires_ht": euros(x.revenue_ht_cents)}
                for x in stats.top_clients[:5]
            ],
        ),
        open="/crm/statistiques",
    )


def stock(ask: Asker, args: arg.Stock) -> ToolOut:
    key, tab = {"to_order": ("order", "commander"), "to_count": ("count", "compter")}.get(
        args.state or "", ("all", None)
    )
    listed = crm_stock.stock_list(ask.db, key, ask.today)
    words = said_words(args.words) if args.words else None
    rows = [r for r in listed.rows if matches(words, [r.product.name, r.product.supplier_ref])]
    states = {"to_order": "à commander", "to_count": "à compter"}
    return ToolOut(
        ok=True,
        facts=said(
            articles_suivis=listed.articles,
            a_commander=listed.to_order,
            a_compter=listed.to_count,
            nombre=len(rows),
            articles=[
                said(
                    article=r.product.name,
                    en_stock=(
                        f"{quantity(r.product.stock_qty)} {r.product.unit}"
                        if r.product.kind == "product"
                        else None
                    ),
                    etat=states.get(r.state),
                    besoin_des_7_jours=quantity(r.need) if float(r.need) else None,
                    deja_commande=quantity(r.on_order) if float(r.on_order) else None,
                    a_commander=quantity(r.suggested) if r.suggested else None,
                    rangement=r.product.storage,
                )
                for r in rows[:ROWS]
            ],
            non_montres=max(len(rows) - ROWS, 0) or None,
        ),
        open=_address("/crm/stock", filtre=tab, q=words),
    )


def price_list(ask: Asker, args: arg.PriceList) -> ToolOut:
    rows = [s for s in pricing.services_out(ask.db, ask.org.id) if matches(args.words, [s.name])]
    return ToolOut(
        ok=True,
        facts=said(
            nombre=len(rows),
            prestations=[
                {"nom": s.name, "prix_ht": unit_price(s.price_cents, s.unit)} for s in rows[:20]
            ],
            non_montrees=max(len(rows) - 20, 0) or None,
        ),
    )


# ---------- a screen -----------------------------------------------------------------------


def _screens(ask: Asker) -> dict[str, str]:
    out = {"tableau_de_bord": "/tableau-de-bord"} if ask.bids or not ask.crm else {}
    if "veille" in ask.org.modules:
        out["annonces"] = "/annonces"
    if ask.bids:
        out |= {"dossiers": "/dossiers", "coffre_fort": "/coffre-fort", "documents": "/documents"}
    if ask.crm:
        out |= {
            "tableau_de_bord_crm": "/crm",
            "planning": "/crm/planning",
            "clients": "/crm/clients",
            "nouveau_client": "/crm/clients?nouveau=1",
            "contrats": "/crm/contrats",
            "chantiers": "/crm/chantiers",
            "stock": "/crm/stock",
            "a_emporter": "/crm/a-emporter",
            "equipe": "/crm/equipe",
        }
    if ask.crm and ask.prices:
        out |= {
            "devis": "/crm/devis",
            "nouveau_devis": "/crm/devis/nouveau",
            "importer_devis": "/crm/devis/importer",
            "factures": "/crm/factures",
            "commandes": "/crm/commandes",
            "statistiques": "/crm/statistiques",
        }
    return out | {"profil": "/profil"}


def open_page(ask: Asker, args: arg.Screen) -> ToolOut:
    screens = _screens(ask)
    if args.screen not in screens:
        return refused("Cet écran n'existe pas pour ce compte.", ecrans=list(screens))
    return ToolOut(ok=True, facts={"ecran_ouvert": args.screen}, open=screens[args.screen])


def _bids_open(ask: Asker) -> bool:
    return ask.bids


def _tenders(ask: Asker) -> bool:
    return ask.bids or has_module(ask.org, "veille")


def _own_prices(ask: Asker) -> bool:
    """The rates, the price list, the look of the quotes: the consultations use them too."""
    return ask.prices and (ask.bids or ask.crm)


# ---------- the registry -------------------------------------------------------------------


@dataclass(frozen=True)
class Tool:
    description: str
    takes: type[BaseModel]
    run: Callable[[Asker, Any], ToolOut]
    allowed: Callable[[Asker], bool]
    rare: bool = False  # told to the model in one line: what it takes, when it calls it


def _records(ask: Asker) -> bool:
    return bool(ask.kinds)


def _crm(ask: Asker) -> bool:
    return ask.crm


def _money(ask: Asker) -> bool:
    return ask.crm and ask.prices


TOOLS: dict[str, Tool] = {
    "find": Tool(
        "Retrouver une fiche par un nom ou un numéro et l'ouvrir à l'écran : un devis, une "
        "facture ou une commande en PDF ; un contrat, un chantier, un client, un dossier "
        "d'appel d'offres, un agent ou un article par sa page.",
        arg.RecordToOpen,
        find,
        _records,
    ),
    "read": Tool(
        "Lire l'essentiel d'une fiche pour répondre à une question sur elle, sans l'ouvrir.",
        arg.Record,
        read,
        _records,
    ),
    "read_tender": Tool(
        "Tout lire d'un dossier d'appel d'offres, par partie : l'analyse du DCE, les critères, "
        "les exigences, les pièces à fournir, les points de vigilance, les commentaires, le "
        "mémoire, ce qu'il manque, les fichiers, les prix.",
        arg.Tender,
        dossier.read_tender,
        _bids_open,
    ),
    "search_tender": Tool(
        "Chercher des mots dans toutes les pièces du DCE d'un dossier (RC, CCTP, CCAP, annexes), "
        "ou relire une page : rend les extraits avec le fichier et la page.",
        arg.TenderSearch,
        dossier.search_tender,
        _bids_open,
    ),
    "read_chapter": Tool(
        "Lire un chapitre du mémoire technique d'un dossier.",
        arg.Chapter,
        dossier.read_chapter,
        _bids_open,
    ),
    "note_on_tender": Tool(
        "Écrire un commentaire de la personne sur l'élément précis de l'analyse dont elle parle "
        "(une exigence, une pièce, la visite…), ou sur toute l'analyse. Gratuit, sauf avec "
        "apply_now.",
        arg.TenderNote,
        comments.note_on_tender,
        _bids_open,
    ),
    "settle_comment": Tool(
        "Valider un commentaire noté (l'IA relit le point et le corrige), garder la version de "
        "l'entreprise, ou effacer un commentaire.",
        arg.CommentDeed,
        comments.settle_comment,
        _bids_open,
    ),
    "rerun_analysis": Tool(
        "Relancer (ou lancer) l'analyse de tout le DCE d'un dossier, avec les commentaires. "
        "Payant en crédits : seulement si la personne le demande.",
        arg.Rerun,
        comments.rerun_analysis,
        _bids_open,
    ),
    "notices": Tool(
        "Les annonces trouvées par la veille : proposées, suivies ou écartées, avec leur note.",
        arg.Notices,
        company.notices,
        lambda ask: "veille" in ask.org.modules,
    ),
    "company": Tool(
        "L'entreprise elle-même : ses attestations et leurs dates, ou son profil.",
        arg.Company,
        company.company,
        _bids_open,
    ),
    "list": Tool(
        "Compter et lister des fiches d'un type, selon leur état, des mots ou une période.",
        arg.Listing,
        list_records,
        _records,
    ),
    "planning": Tool(
        "Les passages d'une période (aujourd'hui sinon), de tous ou d'un agent.",
        arg.Planning,
        planning,
        _crm,
    ),
    "to_do": Tool(
        "Le point du jour, ce qu'il y a à traiter : dates limites des dossiers, attestations, "
        "relances, retards, passages du jour, nouvelles annonces, et les rappels demandés.",
        arg.Nothing,
        to_do,
        lambda ask: ask.bids or ask.crm,
    ),
    "change_company": Tool(
        "L'identité de l'entreprise : nom, adresse, téléphone, e-mail, qui signe les offres, "
        "l'effectif total ; des lignes de l'équipe qui se ressemblent (mêmes personnes ou non).",
        company_details.CompanyChange,
        company_details.change_company,
        lambda _: True,
        rare=True,
    ),
    "change_search": Tool(
        "Ce que la veille cherche : métiers, mots à garder ou à écarter, départements, montants ; "
        "le chiffre d'affaires.",
        company_details.SearchChange,
        company_details.change_search,
        _tenders,
        rare=True,
    ),
    "profile_line": Tool(
        "Une ligne du profil : l'équipe par métier, qui encadre, le matériel, un produit, une "
        "certification, une référence, un engagement (délai de reprise…), une autre information ; "
        "l'ajouter, la corriger, l'enlever.",
        company_details.ProfileLine,
        company_details.profile_line,
        _tenders,
        rare=True,
    ),
    "line_from_file": Tool(
        "La photo d'une machine, la fiche ou l'étiquette d'un produit, un CV joint, déjà donné à "
        "`place_files` : corriger ou compléter ce que Pilao y a lu avant de l'enregistrer dans le "
        "profil, le relire, le jeter.",
        profile_files.LineFromFile,
        profile_files.line_from_file,
        joined.allowed,
        rare=True,
    ),
    "word_to_fill": Tool(
        "Le Word à cases jaunes à faire remplir par quelqu'un (« fais-moi un document à envoyer à "
        "mon chef d'équipe ») : ce qui manque dans un dossier, ou dans le profil ; ou, rendu "
        "rempli, l'enregistrer en gardant aussi les réponses pour les prochains dossiers.",
        word_forms.WordToFill,
        word_forms.word_to_fill,
        joined.allowed,
        rare=True,
    ),
    "profile_and_crm": Tool(
        "Reprendre dans le profil ce que le CRM a déjà (équipe, stock, chantiers), ou mettre dans "
        "le stock les machines et produits du profil.",
        company_details.ProfileAndCrm,
        company_details.profile_and_crm,
        _crm,
        rare=True,
    ),
    "profile_proposals": Tool(
        "Remplir le profil avec les anciens mémoires : les relire, accepter ou écarter ce qu'ils "
        "proposent.",
        company_details.Proposals,
        company_details.profile_proposals,
        _bids_open,
        rare=True,
    ),
    "change_prices": Tool(
        "« Ma liste de prix », « Mes cadences », le taux horaire et ses majorations.",
        company_details.PriceChanges,
        company_details.change_prices,
        _own_prices,
        rare=True,
    ),
    "manage_paper": Tool(
        "Un document du coffre-fort ou un ancien mémoire : le valider avec ses dates, le relire, "
        "changer son type, le supprimer.",
        company_admin.PaperStep,
        company_admin.manage_paper,
        _bids_open,
        rare=True,
    ),
    "members": Tool(
        "Les utilisateurs de Pilao dans l'entreprise : les lister, inviter, renvoyer "
        "l'invitation, changer le rôle ou « Voit les prix », retirer un accès.",
        company_admin.Members,
        company_admin.manage_members,
        lambda _: True,
        rare=True,
    ),
    "document_settings": Tool(
        "Les réglages des devis et factures : modèle, préfixe et prochain numéro, validité, "
        "TVA, acompte, mentions.",
        company_admin.DocumentSettingsStep,
        company_admin.change_document_settings,
        _own_prices,
        rare=True,
    ),
    "billing_settings": Tool(
        "Les réglages de la facturation : IBAN, numéro de TVA, délai de paiement, assurance, "
        "médiateur, mentions.",
        company_admin.BillingSettingsStep,
        company_admin.change_billing_settings,
        _money,
        rare=True,
    ),
    "dce_robot": Tool(
        "Comment Pilao récupère les DCE : au nom de l'entreprise ou anonymement, et le contact.",
        company_admin.RobotStep,
        company_admin.dce_robot,
        _bids_open,
        rare=True,
    ),
    "remind": Tool(
        "Rappeler quelque chose à la personne au moment qu'elle dit, une seule fois, dans Pilao "
        "et par e-mail. Un rappel qui se répète n'existe pas : le dire.",
        arg.Reminder,
        reminders.remind,
        lambda _: True,
    ),
    "change_reminder": Tool(
        "Un rappel déjà demandé : c'est fait, le déplacer, le supprimer.",
        arg.ReminderChange,
        reminders.change_reminder,
        lambda _: True,
    ),
    "remember": Tool(
        "Retenir pour toutes les prochaines conversations ce que la personne demande de retenir "
        "(« retiens que… », « à partir de maintenant… »), ou l'oublier.",
        arg.Memory,
        notes.remember,
        lambda _: True,
    ),
    "figures": Tool(
        "Le chiffre d'affaires, la marge et les encaissements d'une année.",
        arg.Year,
        figures,
        _money,
    ),
    "hours": Tool("Les heures pointées d'un mois, par agent.", arg.Hours, hours, _crm),
    "stock": Tool(
        "Les articles du stock : à commander, à compter, ou par leur nom.",
        arg.Stock,
        stock,
        _crm,
    ),
    "price_list": Tool(
        "Les prestations et leurs prix dans « Ma liste de prix ».",
        arg.PriceList,
        price_list,
        _money,
    ),
    web.TOOL: Tool(
        "Chercher sur Internet ce que Pilao n'a pas : l'adresse, le téléphone ou les horaires "
        "d'un organisme, d'un client, d'un fournisseur ; une règle, un produit, une actualité, "
        "ou une question sans rapport avec Pilao.",
        arg.WebSearch,
        web.search_web,
        web.available,
    ),
    "create_client": Tool(
        "Créer un client : un nom ou un SIRET suffit, Pilao cherche l'entreprise dans le registre "
        "national et remplit la fiche. Un acheteur public ou un particulier se crée sans SIRET.",
        arg.NewClient,
        clients.create_client,
        _crm,
    ),
    "edit_client": Tool(
        "Compléter ou corriger la fiche d'un client : téléphone, e-mail, adresse, une personne à "
        "contacter, une note ; ou l'archiver.",
        arg.ClientChange,
        clients.edit_client,
        _crm,
    ),
    "draft_quote": Tool(
        "Préparer le brouillon d'un devis pour un client qui existe, avec les prix de « Ma liste "
        "de prix ». Il s'envoie ensuite avec send_document.",
        arg.DraftQuote,
        drafts.draft_quote,
        _money,
    ),
    "draft_invoice": Tool(
        "Préparer le brouillon d'une facture depuis un chantier, un devis accepté ou un contrat. "
        "Elle s'envoie ensuite avec send_document.",
        arg.DraftInvoice,
        drafts.draft_invoice,
        _money,
    ),
    "change_lines": Tool(
        "Modifier un devis ou une facture en brouillon, tout en un appel : ajouter, changer ou "
        "retirer des lignes, une remise, le total voulu, la TVA, l'objet, le client ; ou annuler "
        "la dernière modification.",
        arg.DraftChange,
        line_changes.change_lines,
        _money,
    ),
    "send_document": Tool(
        "Envoyer par e-mail un devis, une facture (émise d'abord si c'est un brouillon) ou un bon "
        "de commande, avec son PDF ; ou relancer une facture en retard. Demande un « oui » avant.",
        arg.Sending,
        sending.send_document,
        _money,
    ),
    "import_quote": Tool(
        "Un devis joint à la conversation (Excel, PDF, Word, photo), fait avant ou ailleurs : le "
        "lire, l'enregistrer dans les devis avec son client, l'envoyer au client. Pilao dit "
        "lui-même ici ce qu'il a lu et demande un « oui » quand il le faut.",
        arg.QuoteFile,
        quote_files.import_quote,
        _money,
    ),
    "place_files": Tool(
        "Ranger les fichiers joints à la conversation : un papier de l'entreprise au coffre-fort, "
        "les pièces d'un appel d'offres dans leur dossier (tous en un seul appel), un ancien "
        "mémoire dans les documents ; ou les jeter.",
        arg.FilesToPlace,
        place_files.place_files,
        joined.allowed,
    ),
    "read_file": Tool(
        "Lire un fichier joint à la conversation : ce qu'il dit, ou les pages qui parlent de "
        "quelque chose. Gratuit.",
        arg.FileToRead,
        place_files.read_file,
        joined.allowed,
    ),
    "change_quote": Tool(
        "Faire avancer un devis : noté envoyé, accepté ou perdu, remis en brouillon, copié, "
        "supprimé, ou devenu un chantier ou un contrat.",
        arg.QuoteStep,
        crm_acts.change_quote,
        _money,
    ),
    "change_invoice": Tool(
        "Faire avancer une facture : l'émettre, noter un paiement reçu, l'annuler par un avoir, "
        "la copier, supprimer un brouillon.",
        arg.InvoiceStep,
        crm_acts.change_invoice,
        _money,
    ),
    "change_supplier": Tool(
        "Un fournisseur : créer sa fiche, la compléter ou la corriger, l'archiver.",
        arg.SupplierChange,
        supplies.change_supplier,
        _money,
    ),
    "write_order": Tool(
        "Écrire un bon de commande à un fournisseur, tout en un appel : ses articles, quantités "
        "et prix (ceux du stock sont connus) ; ou corriger un brouillon. Pilao demande lui-même "
        "s'il faut créer le fournisseur, puis s'il faut passer la commande.",
        arg.NewOrder,
        supplies.write_order,
        _money,
    ),
    "change_order": Tool(
        "Faire avancer une commande : préparer ce qui manque au stock, la passer, noter ce qui "
        "est arrivé, la clore, l'annuler, changer sa date, supprimer un brouillon.",
        arg.OrderStep,
        crm_acts.change_order,
        _money,
    ),
    "change_stock": Tool(
        "Corriger le stock d'un article : ce qui est compté, ce qui entre ou ce qui sort.",
        arg.StockChange,
        crm_acts.change_stock,
        _crm,
    ),
    "change_visit": Tool(
        "Le planning : déplacer un passage, changer ses agents, l'annuler, le rétablir, le noter "
        "fait, ou en ajouter un à un chantier ou un contrat.",
        arg.VisitStep,
        visits.change_visit,
        _crm,
    ),
    "create_project": Tool(
        "Créer un chantier pour un client, avec son premier passage si le jour est dit.",
        arg.NewProject,
        crm_acts.new_project,
        _crm,
    ),
    "create_contract": Tool(
        "Créer un contrat d'entretien pour un client : prestation, montant, date de début.",
        arg.NewContract,
        crm_acts.new_contract,
        _money,
    ),
    "change_work": Tool(
        "Terminer, annuler ou rouvrir un chantier ; mettre en pause, reprendre ou arrêter un "
        "contrat ; supprimer l'un ou l'autre, créé par erreur.",
        arg.WorkStep,
        crm_acts.change_work,
        _crm,
    ),
    "create_agent": Tool(
        "Ajouter une personne à l'équipe du planning.",
        arg.NewAgent,
        crm_acts.new_agent,
        _crm,
    ),
    "create_product": Tool(
        "Ajouter un article au stock.",
        arg.NewProduct,
        crm_acts.new_product,
        _crm,
    ),
    "draft_details": Tool(
        "Ce qu'un devis ou une facture dit en plus de ses lignes : le numéro et l'acompte d'un "
        "devis, l'adresse d'intervention, la note, le numéro d'engagement et le code service.",
        draft_details_svc.DraftDetails,
        draft_details_svc.draft_details,
        _money,
        rare=True,
    ),
    "client_details": Tool(
        "Les adresses d'intervention d'un client ; enlever un contact ou une note.",
        crm_details.ClientDetails,
        crm_details.client_details,
        _crm,
        rare=True,
    ),
    "change_agent": Tool(
        "Un agent de l'équipe : corriger sa fiche, son contrat, lui envoyer ou couper son lien, l'archiver.",
        crm_details.AgentChange,
        crm_details.change_agent,
        _crm,
        rare=True,
    ),
    "change_product": Tool(
        "Un article du stock : prix, fournisseur, rangement, seuil d'alerte, marque, bruit, norme, "
        "vérification ; l'archiver.",
        crm_details.ProductChange,
        crm_details.change_product,
        _crm,
        rare=True,
    ),
    "change_contract": Tool(
        "Un contrat : montant, dates, préavis, reconduction, facturation, adresse.",
        crm_details.ContractChange,
        crm_details.change_contract,
        _money,
        rare=True,
    ),
    "set_rhythm": Tool(
        "Le rythme d'un contrat : ses jours, heures et agents habituels.",
        crm_details.ContractRhythm,
        crm_details.set_rhythm,
        _crm,
        rare=True,
    ),
    "change_project": Tool(
        "Un chantier : son nom, son adresse, sa note.",
        crm_details.ProjectChange,
        crm_details.change_project,
        _crm,
        rare=True,
    ),
    "visit_details": Tool(
        "Sur un passage : la consigne, les heures d'un agent, les produits utilisés, ce qu'il "
        "faut emporter, chargé ou rapporté.",
        crm_details.VisitDetails,
        crm_details.visit_details,
        _crm,
        rare=True,
    ),
    "usual_items": Tool(
        "La liste « À emporter » habituelle d'un contrat ou d'un chantier.",
        crm_details.UsualItems,
        crm_details.usual_items,
        _crm,
        rare=True,
    ),
    "client_requests": Tool(
        "Les demandes de clients reçues par Pilao : les lire, envoyer le devis préparé, ne pas "
        "répondre, régler la distance.",
        request_acts.ClientRequests,
        request_acts.client_requests,
        lambda ask: _money(ask) and has_module(ask.org, "demandes"),
        rare=True,
    ),
    "create_tender": Tool(
        "Ouvrir un dossier : un appel d'offres, ou une consultation (un devis demandé par une "
        "entreprise).",
        arg.NewTender,
        tender_acts.new_tender,
        _bids_open,
    ),
    "change_tender": Tool(
        "Changer un dossier : son état (on répond, déposé, gagné, perdu, abandonné), sa date "
        "limite, son intitulé, son acheteur, le montant déposé.",
        arg.TenderChange,
        tender_acts.change_tender,
        _bids_open,
    ),
    "work_on_tender": Tool(
        "Faire avancer la réponse : récupérer le DCE, préparer ou rédiger le mémoire, préparer "
        "DC1, DC2 et les listes, faire le PDF, le Word ou le ZIP du dossier.",
        arg.TenderWork,
        tender_acts.work_on_tender,
        _bids_open,
    ),
    "price_tender": Tool(
        "L'étape Prix d'un dossier, tout en un appel : heures ou prix des lignes, heures "
        "proposées, taux horaire, tous les prix plus hauts ou plus bas, fichier de l'acheteur "
        "rempli, devis d'une consultation ; ou annuler la dernière modification.",
        arg.TenderPrices,
        price_acts.price_tender,
        lambda ask: _bids_open(ask) and ask.prices,
    ),
    "change_memoir": Tool(
        "Changer une phrase, un chiffre ou un passage du mémoire comme la personne le dit, y "
        "ajouter quelque chose, ce qu'il y a dans un fichier joint par exemple, ou annuler la "
        "dernière correction. Le reste du texte ne bouge pas.",
        arg.MemoirChange,
        memoir_acts.change_memoir,
        _bids_open,
    ),
    "rewrite_chapter": Tool(
        "Faire rédiger de nouveau un chapitre ENTIER du mémoire, seulement si la personne le "
        "demande. Pour changer un passage : change_memoir.",
        arg.ChapterRewrite,
        tender_acts.rewrite_chapter,
        _bids_open,
    ),
    "tender_details": Tool(
        "Un dossier : le résultat et le classement, le lot, le contact ; choisir entre deux "
        "dates limites ; l'adresse de la consultation ; le type d'une pièce ; les zones à "
        "nettoyer ; le contrat d'un dossier gagné ; relire les documents d'une consultation ; "
        "l'archiver ou le supprimer.",
        tender_details.TenderDetails,
        tender_details.tender_details,
        _bids_open,
        rare=True,
    ),
    "put_back": Tool(
        "Remettre ce qui a été archivé (un dossier, un client, un agent, un article, un "
        "fournisseur), ou dire ce qui est archivé.",
        archives.PutBack,
        archives.put_back,
        lambda ask: ask.bids or ask.crm,
        rare=True,
    ),
    "memoir_plan": Tool(
        "Le plan du mémoire (chapitres, longueur, références citées), la vérification des "
        "exigences, les versions d'un chapitre ; un chapitre relu, un chiffre signalé qui est "
        "juste, une correction gardée.",
        tender_details.MemoirPlan,
        tender_details.memoir_plan,
        _bids_open,
        rare=True,
    ),
    "dce_mail": Tool(
        "L'adresse e-mail des DCE et les e-mails à classer : les ranger dans un dossier, en "
        "faire un dossier, les écarter.",
        tender_details.DceMail,
        tender_details.dce_mail,
        _bids_open,
        rare=True,
    ),
    "fill_missing": Tool(
        "Écrire ce que la personne répond à ce qui manque : étape « À remplir » (équipe, "
        "engagements…), documents (DC1, DC2, listes, planning), mémoire ; corriger une ligne ; "
        "accepter un engagement ; garder une réponse pour les prochains dossiers. Plusieurs "
        "réponses en une fois. Gratuit.",
        arg.MissingFilled,
        filling.fill_missing,
        _bids_open,
    ),
    "follow_notice": Tool(
        "Suivre une annonce (ouvre son dossier), l'écarter ou la remettre dans la liste.",
        arg.NoticeStep,
        tender_acts.follow_notice,
        lambda ask: "veille" in ask.org.modules,
    ),
    "who_won": Tool(
        "Qui a gagné ce marché avant (le titulaire actuel), à quel montant, jusqu'à quand, avec "
        "combien d'offres, et les autres marchés de cet acheteur, d'après les données publiques. "
        "Pour un dossier ou une annonce. Gratuit.",
        arg.WhoWon,
        tender_acts.who_won,
        lambda ask: ask.bids or "veille" in ask.org.modules,
    ),
    "open_file": Tool(
        "Ouvrir un fichier à l'écran pour que la personne le voie : une pièce du DCE (CCTP, RC, "
        "bordereau…) à la bonne page, le PDF d'un devis, d'une facture ou d'une commande, le "
        "mémoire, un papier du coffre-fort.",
        arg.FileToOpen,
        files.open_file,
        _records,
    ),
    "open_page": Tool("Ouvrir un écran de Pilao.", arg.Screen, open_page, lambda _: True),
}


def _narrowed(ask: Asker, name: str, schema: dict[str, Any]) -> dict[str, Any]:
    """The choices this account has: the model is not told of the others."""
    fields = schema["properties"]
    if name in ("find", "read", "list"):
        fields["kind"]["enum"] = [k for k in fields["kind"]["enum"] if k in ask.kinds]
    if name == "open_file":
        seen = [*ask.kinds, *(["paper"] if ask.bids else [])]
        fields["kind"]["enum"] = [k for k in fields["kind"]["enum"] if k in seen]
    if name == "list":
        states = "; ".join(
            f"{NAMES[k]} : " + ", ".join(f"{s} ({n})" for s, (_, n) in _LISTS[k].states.items())
            for k in ask.kinds
            if k in _LISTS
        )
        fields["state"]["description"] += states
    if name == "open_page":
        fields["screen"]["enum"] = list(_screens(ask))
    return schema


def declarations(ask: Asker) -> list[ToolDeclarationOut]:
    return [
        ToolDeclarationOut(
            name=name,
            description=tool.description,
            parameters=_narrowed(ask, name, arg.declared(tool.takes)),
        )
        for name, tool in TOOLS.items()
        if tool.allowed(ask)
    ]


def _kind(schema: dict[str, Any]) -> str:
    if "enum" in schema:
        return " | ".join(schema["enum"])
    if schema["type"] == "array":
        return f"liste de {_kind(schema['items']) or 'textes'}"
    if schema["type"] == "object":
        return "{" + " ; ".join(_fields(schema)) + "}"
    return {"integer": "entier", "number": "nombre", "boolean": "true | false"}.get(
        schema["type"], ""
    )


def _fields(schema: dict[str, Any]) -> list[str]:
    out = []
    for name, field in schema["properties"].items():
        said = " ".join(str(field.get("description", "")).replace(arg.WHAT, "").split())
        choices = field.get("enum", [])
        # each choice explained: not listed a second time
        kind = "" if choices and all(f"{c}" in said for c in choices) else _kind(field)
        out.append(
            name
            + ("*" if name in schema.get("required", []) else "")
            + (f" ({kind})" if kind else "")
            + (f" : {said.replace(' ()', '')}" if said else "")
        )
    return out


# before the tools told in one line: calling one without a word gives what it takes
RARER = (
    "Moins courants, sans ce qu'on leur donne : appelle d'abord l'outil avec {}, Pilao répond "
    "ce qu'il lui faut (`a_lui_donner`), puis appelle-le pour de bon :"
)


def written(ask: Asker) -> str:
    """The tools of this account as the model reads them at every step: a line for each and one
    for each of its arguments, three times shorter than their schemas."""
    lines, rarer = [], []
    for tool in declarations(ask):
        line = f"- {tool.name} : {tool.description}"
        if TOOLS[tool.name].rare:
            rarer.append(line)
        else:
            lines += [line, *(f"    {field}" for field in _fields(tool.parameters))]
    return "\n".join([*lines, *([RARER, *rarer] if rarer else [])])


def _wrong(exc: ValidationError) -> str:
    return ", ".join(sorted({".".join(str(p) for p in e["loc"]) for e in exc.errors()}))


def _what_it_takes(ask: Asker, name: str, **more: Any) -> ToolOut:
    fields = _fields(_narrowed(ask, name, arg.declared(TOOLS[name].takes)))
    return ToolOut(ok=False, facts={"a_lui_donner": fields} | more)


def run(ask: Asker, name: str, args: dict[str, Any]) -> ToolOut:
    """What a tool gives. Never an exception: the model is told what is wrong, in French."""
    tool = TOOLS.get(name)
    if tool is None or not tool.allowed(ask):
        return refused("Cet outil n'existe pas pour ce compte.")
    if tool.rare and not args:  # asked what it takes
        return _what_it_takes(ask, name)
    try:
        taken = tool.takes.model_validate(args)
    except ValidationError as exc:
        if tool.rare:
            return _what_it_takes(ask, name, mal_ecrit=_wrong(exc))
        return refused("Il manque une information, ou elle est mal écrite.", champs=_wrong(exc))
    try:
        return tool.run(ask, taken)
    except ApiError as exc:  # the screens' own refusals: already said for a person
        ask.db.rollback()
        return refused(exc.message)
    except Exception:
        logger.exception("the tool %s failed", name)
        ask.db.rollback()
        return refused(FAILED)


def used(ask: Asker, name: str, args: dict[str, Any]) -> ToolOut:
    """``run``, written in the journal of the conversation."""
    out = run(ask, name, args)
    if ask.talk is not None:
        journal.used(ask.db, ask.talk, name, args, out)
    return out
