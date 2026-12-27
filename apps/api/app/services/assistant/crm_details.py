"""What the CRM's pages change on a record (ADR-097): the addresses of a client, an agent, an
article, a contract and its rhythm, a visit. Rarer than the rest: the model reads one line for
each tool, and what it takes when it calls it."""

import uuid
from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal
from typing import Annotated, Any, Literal

from pydantic import Field, ValidationError

from app.domain.assistant import duration, euros, long_day
from app.domain.crm import normalize_name
from app.domain.crm_billing import round_cents
from app.schemas.assistant import CardOut, ToolOut
from app.schemas.crm import Billing, ContractIn, SiteIn
from app.schemas.crm_execution import (
    AgentIn,
    ClockIn,
    ProductIn,
    ProductOut,
    ProjectIn,
    ScheduleIn,
    SlotIn,
    UsageIn,
    VisitIn,
    VisitOut,
)
from app.schemas.crm_logistics import ExtraIn, PickItemIn, PickItemsIn, Rhythm
from app.schemas.crm_search import SearchItemOut
from app.services import crm_clients, crm_contracts, crm_picks, crm_projects, crm_team, crm_visits
from app.services.assistant.arguments import (
    WHAT,
    Arguments,
    Clock,
    Day,
    Figure,
    Maybe,
    Minutes,
    Text,
    Words,
    Yes,
)
from app.services.assistant.asker import Asker
from app.services.assistant.crm_acts import asks, done, sure
from app.services.assistant.facts import quantity
from app.services.assistant.records import choose, one_of
from app.services.assistant.visits import agents_named, told_visit, visit_named
from app.services.documents import PARIS

# ---------- a client --------------------------------------------------------------------------


class ClientDetails(Arguments):
    what: Words = Field(description="Le client. " + WHAT)
    step: Literal[
        "add_address", "edit_address", "remove_address", "remove_contact", "remove_note"
    ] = Field(description="Une adresse d'intervention, un contact ou une note du client.")
    which: Words | None = Field(
        default=None,
        description="Le nom de l'adresse (« Entrepôt ») ou du contact, ou des mots de la note.",
    )
    name: Words | None = Field(default=None, description="edit_address : son nouveau nom.")
    address: Words | None = Field(default=None, description="Numéro et rue.")
    postal_code: Words | None = None
    city: Words | None = None


def _address(ask: Asker, item: SearchItemOut, args: ClientDetails) -> ToolOut:
    sites = crm_clients.client_out(ask.db, crm_clients.get_client(ask.db, item.id)).sites
    given = {
        "address_line": args.address,
        "postal_code": args.postal_code,
        "city": args.city,
    }
    said = {k: v for k, v in given.items() if v is not None}
    if args.step == "add_address":
        if args.which is None:
            return asks("Quel nom donner à cette adresse (« Entrepôt », « Siège ») ?", item)
        if any(normalize_name(s.name) == normalize_name(args.which) for s in sites):
            text = "Cette adresse est déjà sur sa fiche : rien n'est ajouté."
            return done(ask, "client", item.id, text)
        crm_clients.add_site(ask.db, ask.user, item.id, SiteIn(name=args.which, **said))
        return done(ask, "client", item.id, f"Adresse ajoutée : {args.which}.")
    site = choose(sites, args.which, lambda s: s.name, "Quelle adresse ?")
    if isinstance(site, ToolOut):
        return site
    if args.step == "remove_address":
        waits = sure(ask, item, f"J'enlève l'adresse « {site.name} » ?", "address", site.id)
        if waits is not None:
            return waits
        crm_clients.delete_site(ask.db, site.id)
        return done(ask, "client", item.id, "Adresse enlevée.")
    if args.name:
        said["name"] = args.name
    if not said:
        return asks("Que faut-il changer à cette adresse ?", item)
    kept = site.model_dump(include=set(SiteIn.model_fields))
    crm_clients.update_site(ask.db, site.id, SiteIn(**kept | said))
    return done(ask, "client", item.id, "Adresse corrigée.")


def client_details(ask: Asker, args: ClientDetails) -> ToolOut:
    item = one_of(ask, args.what, ["client"])
    if isinstance(item, ToolOut):
        return item
    if args.step.endswith("_address"):
        return _address(ask, item, args)
    page = crm_clients.client_out(ask.db, crm_clients.get_client(ask.db, item.id))
    if args.step == "remove_contact":
        contact = choose(page.contacts, args.which, lambda c: c.name, "Quel contact enlever ?")
        if isinstance(contact, ToolOut):
            return contact
        waits = sure(ask, item, f"J'enlève le contact {contact.name} ?", "contact", contact.id)
        if waits is not None:
            return waits
        crm_clients.delete_contact(ask.db, contact.id)
        return done(ask, "client", item.id, "Contact enlevé.")
    notes = [e for e in page.history if e.kind == "note"]
    note = choose(notes, args.which, lambda e: e.title, "Quelle note enlever ?")
    if isinstance(note, ToolOut):
        return note
    waits = sure(ask, item, f"J'enlève la note « {note.title[:120]} » ?", "note", note.id)
    if waits is not None:
        return waits
    crm_clients.delete_note(ask.db, note.id)
    return done(ask, "client", item.id, "Note enlevée.")


# ---------- an agent --------------------------------------------------------------------------


class AgentChange(Arguments):
    what: Words = Field(description="L'agent.")
    step: Literal["edit", "archive", "link", "cut_link"] = Field(
        description="edit ; archive : il ne travaille plus ici ; link : lui envoyer son lien "
        "personnel ; cut_link : couper son lien."
    )
    name: Words | None = None
    phone: Words | None = None
    role: Words | None = Field(default=None, description="« Agent d'entretien »…")
    contract: Literal["cdi", "cdd", "temp", "apprentice"] | None = Field(
        default=None, description="Son contrat ; temp : intérimaire."
    )
    hourly_cost_euros: Figure | None = Field(
        default=None, gt=0, le=1000, description="Son coût horaire chargé, s'il est dicté."
    )


def change_agent(ask: Asker, args: AgentChange) -> ToolOut:
    item = one_of(ask, args.what, ["agent"])
    if isinstance(item, ToolOut):
        return item
    agent = crm_team.get_agent(ask.db, item.id)
    if args.step == "link":
        share = CardOut(
            kind="agent_link",
            id=agent.id,
            title=f"Lien de {agent.name}",
            detail=agent.name,
            href=item.href,
        )
        text = "Le message est prêt : touchez « Envoyer son lien »."
        known = {"a_savoir": "Son lien actuel s'arrêtera."} if agent.link_token_hash else {}
        return ToolOut(ok=True, facts={"fait": text, **known}, cards=[share])
    if args.step == "cut_link":
        waits = sure(ask, item, f"Je coupe le lien de {agent.name} ?", "cut", agent.id)
        if waits is not None:
            return waits
        crm_team.cut_link(ask.db, ask.user, agent.id)
        return done(ask, "agent", agent.id, "Son lien ne marche plus.")
    if args.step == "archive":
        question = f"{agent.name} quitte l'équipe : je l'enlève de ses passages à venir ?"
        waits = sure(ask, item, question, "archive", agent.id)
        if waits is not None:
            return waits
        crm_team.remove_agent(ask.db, ask.user, agent.id, ask.today)
        text = f"{agent.name} n'est plus dans l'équipe."
        return ToolOut(ok=True, facts={"fait": text}, open="/crm/equipe")
    said: dict[str, Any] = {
        "name": args.name,
        "phone": args.phone,
        "qualification": args.role,
        "contract_type": args.contract,
    }
    if ask.prices and args.hourly_cost_euros is not None:
        if ask.told(args.hourly_cost_euros) is None:
            return asks("Quel est son coût horaire ?", item)
        said["hourly_cost_cents"] = round_cents(args.hourly_cost_euros * 100)
    said = {k: v for k, v in said.items() if v is not None}
    if not said:
        return asks("Que faut-il changer sur sa fiche ?", item)
    kept = {f: getattr(agent, f) for f in AgentIn.model_fields}
    crm_team.update_agent(ask.db, ask.user, agent.id, AgentIn(**kept | said))
    return done(ask, "agent", agent.id, "Fiche de l'agent corrigée.")


# ---------- an article ------------------------------------------------------------------------


class ProductChange(Arguments):
    what: Words = Field(description="Le nom de l'article.")
    step: Literal["edit", "archive"]
    name: Words | None = None
    unit: Words | None = None
    cost_euros: Figure | None = Field(default=None, ge=0, le=10**6, description="Prix d'achat HT.")
    price_euros: Figure | None = Field(default=None, ge=0, le=10**6, description="Prix de vente.")
    supplier: Words | None = None
    supplier_ref: Words | None = Field(default=None, description="Sa référence chez lui.")
    storage: Words | None = Field(default=None, description="Son rangement au dépôt.")
    alert: Figure | None = Field(default=None, ge=0, description="Prévenir sous cette quantité.")
    reorder: Figure | None = Field(default=None, gt=0, description="Combien en commander.")
    equipment: Maybe = Field(
        default=None, description="true : du matériel, jamais décompté ; false : un produit."
    )
    brand: Words | None = None
    model: Words | None = Field(default=None, description="Son modèle ou sa référence.")
    category: Words | None = Field(default=None, description="Matériel : « Autolaveuse ».")
    noise_db: int | None = Field(default=None, ge=0, le=140, description="Matériel : son bruit.")
    checked_on: Day | None = Field(default=None, description="Matériel : dernière vérification.")
    owned: Literal["owned", "rented"] | None = None
    usage: Words | None = Field(default=None, description="Produit : à quoi il sert.")
    standard: Words | None = Field(default=None, description="Produit : sa norme, son écolabel.")
    sheet_date: Day | None = Field(default=None, description="La date de sa fiche de sécurité.")


def change_product(ask: Asker, args: ProductChange) -> ToolOut:
    item = one_of(ask, args.what, ["product"])
    if isinstance(item, ToolOut):
        return item
    product = crm_team.get_product(ask.db, item.id)
    if args.step == "archive":
        waits = sure(ask, item, f"J'archive l'article « {product.name} » ?", "archive", product.id)
        if waits is not None:
            return waits
        crm_team.remove_product(ask.db, ask.user, product.id)
        text = f"« {product.name} » est archivé."
        return ToolOut(ok=True, facts={"fait": text}, open="/crm/stock")
    said: dict[str, Any] = {
        "name": args.name,
        "unit": args.unit,
        "supplier_ref": args.supplier_ref,
        "storage": args.storage,
        "alert_qty": args.alert,
        "reorder_qty": args.reorder,
        "brand": args.brand,
        "model": args.model,
        "category": args.category,
        "noise_db": args.noise_db,
        "last_check_on": args.checked_on,
        "ownership": args.owned,
        "usage": args.usage,
        "standard": args.standard,
        "sheet_date": args.sheet_date,
        "kind": None if args.equipment is None else "equipment" if args.equipment else "product",
    }
    if ask.prices:
        for field, value in (("cost_cents", args.cost_euros), ("price_cents", args.price_euros)):
            if value is not None and ask.told(value) is None:
                return asks(f"« {product.name} » : à quel prix ?", item)
            said[field] = None if value is None else round_cents(value * 100)
        if args.supplier is not None:
            supplier = one_of(ask, args.supplier, ["supplier"])
            if isinstance(supplier, ToolOut):
                return supplier
            said["supplier_id"] = supplier.id
    said = {k: v for k, v in said.items() if v is not None}
    if not said:
        return asks("Que faut-il changer sur cet article ?", item)
    kept = {f: getattr(product, f) for f in ProductIn.model_fields if f != "stock_qty"}
    crm_team.update_product(ask.db, ask.user, product.id, ProductIn(**kept | said))
    return done(ask, "product", product.id, "Article corrigé.")


# ---------- a contract, a project --------------------------------------------------------------

_YEARLY = {"month": 12, "quarter": 4, "year": 1}


class ContractChange(Arguments):
    what: Words = Field(description="Le contrat. " + WHAT)
    title: Words | None = None
    address: Words | None = Field(default=None, description="Le nom d'une adresse du client.")
    amount_euros: Figure | None = Field(
        default=None, ge=0, le=10**8, description="HT, s'il est dit."
    )
    per: Literal["month", "quarter", "year"] | None = Field(
        default=None, description="Ce montant est par mois, par trimestre ou par an."
    )
    billing: Billing | None = Field(default=None, description="Facturé tous les…")
    invoice_at: Literal["start", "end"] | None = Field(
        default=None, description="Facturé au début ou à la fin de la période."
    )
    start: Day | None = None
    end: Day | None = None
    renewal: Maybe = Field(default=None, description="Reconduction tacite : true ou false.")
    notice_days: int | None = Field(default=None, ge=0, le=365, description="Préavis, en jours.")
    times: int | None = Field(default=None, ge=1, le=1000, description="Passages : combien…")
    times_per: Literal["week", "month", "year"] | None = Field(default=None, description="… par.")
    engagement_number: Words | None = Field(
        default=None, description="Le numéro d'engagement d'un client public."
    )
    service_code: Words | None = Field(default=None, description="Son code service (Chorus).")
    number: Words | None = Field(default=None, description="Le numéro du contrat.")
    note: Text | None = None


def change_contract(ask: Asker, args: ContractChange) -> ToolOut:
    item = one_of(ask, args.what, ["contract"])
    if isinstance(item, ToolOut):
        return item
    contract = crm_contracts.get_contract(ask.db, item.id)
    said: dict[str, Any] = {
        "title": args.title,
        "billing": args.billing,
        "billing_timing": args.invoice_at,
        "starts_on": args.start,
        "ends_on": args.end,
        "tacit_renewal": args.renewal,
        "notice_days": args.notice_days,
        "engagement_number": args.engagement_number,
        "service_code": args.service_code,
        "number": args.number,
        "notes": args.note,
    }
    if args.times is not None and args.times_per is not None:
        said |= {"frequency_count": args.times, "frequency_period": args.times_per}
    if args.amount_euros is not None:
        if ask.told(args.amount_euros) is None or args.per is None:
            return asks("Quel montant HT, par mois, par trimestre ou par an ?", item)
        said["annual_price_cents"] = round_cents(args.amount_euros * 100) * _YEARLY[args.per]
    if args.address is not None:
        site = _site(ask, contract.client_id, args.address)
        if isinstance(site, ToolOut):
            return site
        said["site_id"] = site
    said = {k: v for k, v in said.items() if v is not None}
    if not said:
        return asks("Que faut-il changer sur ce contrat ?", item)
    kept = {f: getattr(contract, f) for f in ContractIn.model_fields}
    try:
        data = ContractIn(**kept | said)
    except ValidationError as exc:
        return asks(str(exc.errors()[0]["msg"]).removeprefix("Value error, "), item)
    now = crm_contracts.update_contract(ask.db, ask.user, contract.id, data)
    return done(
        ask,
        "contract",
        contract.id,
        "Contrat modifié.",
        montant_par_an=f"{euros(now.annual_price_cents)} HT",
        date_limite_de_resiliation=long_day(now.notice_deadline),
    )


def _site(ask: Asker, client_id: uuid.UUID, words: str) -> uuid.UUID | ToolOut:
    sites = crm_clients.client_out(ask.db, crm_clients.get_client(ask.db, client_id)).sites
    site = choose(sites, words, lambda s: s.name, "Quelle adresse de ce client ?")
    return site if isinstance(site, ToolOut) else site.id


Weekday = Literal["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]
_DAYS = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")
_JOURS = ("lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche")


class Turn(Arguments):
    days: Annotated[list[Weekday], Field(min_length=1, max_length=7)]
    time: Clock
    minutes: Minutes
    agents: list[Words] = Field(default_factory=list, max_length=10)


class ContractRhythm(Arguments):
    what: Words = Field(description="Le contrat. " + WHAT)
    slots: Annotated[list[Turn], Field(max_length=14)] = Field(
        description="Tout le rythme, qui remplace l'ancien ; une liste vide l'enlève."
    )
    every_weeks: int = Field(default=1, ge=1, le=52, description="2 : une semaine sur deux.")
    holidays: Literal["skip", "keep"] | None = Field(
        default=None, description="Les jours fériés : skip (pas de passage) ou keep."
    )


def set_rhythm(ask: Asker, args: ContractRhythm) -> ToolOut:
    item = one_of(ask, args.what, ["contract"])
    if isinstance(item, ToolOut):
        return item
    slots, told = [], []
    for turn in args.slots:
        agents = agents_named(ask, turn.agents)
        if isinstance(agents, ToolOut):
            return agents
        numbers = sorted({_DAYS.index(d) for d in turn.days})
        slots += [
            SlotIn(weekday=n, start_time=turn.time, duration_minutes=turn.minutes, agent_ids=agents)
            for n in numbers
        ]
        who = f" avec {', '.join(turn.agents)}" if turn.agents else ", sans agent"
        days = " et ".join(_JOURS[n] for n in numbers)
        told.append(f"{days} à {turn.time:%H:%M}, {duration(turn.minutes)}{who}")
    if len(slots) > 14:
        return asks("Un contrat a 14 passages par semaine au plus. Lesquels garder ?", item)
    before = crm_visits.get_schedule(ask.db, item.id)
    rhythm = " ; ".join(told) or "plus aucun passage"
    if args.every_weeks > 1:
        rhythm += f", toutes les {args.every_weeks} semaines"
    if before.slots:  # the visits to come are made again
        question = f"Nouveau rythme : {rhythm}. Je refais les passages à venir ?"
        waits = sure(ask, item, question, "rhythm", rhythm)
        if waits is not None:
            return waits
    data = ScheduleIn(
        every_weeks=args.every_weeks, holidays=args.holidays or before.holidays, slots=slots
    )
    crm_visits.set_schedule(ask.db, ask.user, item.id, data, ask.today)
    return done(ask, "contract", item.id, f"Rythme écrit : {rhythm}.")


class ProjectChange(Arguments):
    what: Words = Field(description="Le chantier. " + WHAT)
    title: Words | None = None
    address: Words | None = Field(default=None, description="Le nom d'une adresse du client.")
    note: Text | None = Field(default=None, description="La note du chantier, en entier.")


def change_project(ask: Asker, args: ProjectChange) -> ToolOut:
    item = one_of(ask, args.what, ["project"])
    if isinstance(item, ToolOut):
        return item
    project = crm_projects.get_project(ask.db, item.id)
    said: dict[str, Any] = {"title": args.title, "notes": args.note}
    if args.address is not None:
        site = _site(ask, project.client_id, args.address)
        if isinstance(site, ToolOut):
            return site
        said["site_id"] = site
    said = {k: v for k, v in said.items() if v is not None}
    if not said:
        return asks("Que faut-il changer sur ce chantier ?", item)
    kept = {f: getattr(project, f) for f in ProjectIn.model_fields}
    crm_projects.update_project(ask.db, ask.user, item.id, ProjectIn(**kept | said))
    return done(ask, "project", item.id, "Chantier modifié.")


# ---------- a visit ---------------------------------------------------------------------------


class VisitDetails(Arguments):
    step: Literal[
        "note",
        "clock",
        "used",
        "remove_used",
        "bring",
        "remove_bring",
        "loaded",
        "not_loaded",
        "returned",
    ] = Field(
        description="note : la consigne du bureau ; clock : corriger l'arrivée et le départ d'un "
        "agent ; used : un produit utilisé ; remove_used ; bring : un article à emporter ce "
        "jour-là ; remove_bring ; loaded, not_loaded : chargé ou non (sans article : tout est "
        "chargé) ; returned : rapporté."
    )
    what: Words | None = Field(default=None, description="Le client, le chantier ou le contrat.")
    day: Day | None = Field(default=None, description="Le jour du passage.")
    person: Words | None = Field(default=None, description="L'agent.")
    note: Text | None = None
    arrived: Clock | None = None
    left: Clock | None = None
    article: Words | None = None
    quantity: Figure | None = Field(default=None, gt=0, le=10**6)


def _instant(day: date, at: time) -> datetime:
    return datetime.combine(day, at, PARIS).astimezone(UTC)


def _clock(ask: Asker, visit: VisitOut, args: VisitDetails) -> ToolOut:
    agent = choose(visit.agents, args.person, lambda a: a.name, "Les heures de quel agent ?")
    if isinstance(agent, ToolOut):
        return agent
    if args.arrived is None and args.left is None:
        return asks(f"À quelle heure {agent.name} est arrivé, et parti ?")
    arrived = _instant(visit.day, args.arrived) if args.arrived else agent.arrived_at
    left = _instant(visit.day, args.left) if args.left else agent.left_at
    if arrived is None:
        return asks(f"À quelle heure {agent.name} est arrivé ?")
    if left is not None and left < arrived:  # a night's work ends the next day
        left += timedelta(days=1)
    data = ClockIn(arrived_at=arrived, left_at=left)
    now = crm_visits.correct_clock(ask.db, ask.user, visit.id, agent.agent_id, data)
    return told_visit(now, f"Heures de {agent.name} corrigées.")


def _article(ask: Asker, words: str | None) -> ProductOut | ToolOut:
    if words is None:
        return asks("Quel article ?")
    return choose(crm_team.list_products(ask.db), words, lambda p: p.name, "Quel article ?")


def _brought(ask: Asker, visit: VisitOut, args: VisitDetails) -> ToolOut:
    """What the visit takes from the depot."""
    lines = crm_picks.visit_picks(ask.db, visit.id)
    if args.step == "bring":
        article = _article(ask, args.article)
        if isinstance(article, ToolOut):
            return article
        extra = ExtraIn(product_id=article.id, quantity=args.quantity or Decimal(1), note=args.note)
        crm_picks.add_extra(ask.db, ask.user, visit.id, extra)
        return told_visit(visit, f"À emporter : {article.name} × {quantity(extra.quantity)}.")
    if args.step == "loaded" and args.article is None and lines:  # « tout est chargé »
        for each in lines:
            crm_picks.office_load(ask.db, ask.user, visit.id, each.product_id)
        return told_visit(visit, f"Tout est chargé : {len(lines)} article(s).")
    line = choose(lines, args.article, lambda x: x.product_name, "Quel article de la liste ?")
    if isinstance(line, ToolOut):
        return line
    if args.step == "remove_bring":
        if not line.added_ids:
            return asks(
                f"« {line.product_name} » est dans la liste habituelle : faut-il l'enlever de "
                "tous les passages ?"
            )
        for extra_id in line.added_ids:
            crm_picks.remove_extra(ask.db, ask.user, visit.id, extra_id)
        text = f"{line.product_name} : enlevé de la liste de ce passage."
    elif args.step == "loaded":
        crm_picks.office_load(ask.db, ask.user, visit.id, line.product_id)
        text = f"{line.product_name} : chargé."
    elif args.step == "not_loaded":
        crm_picks.office_unload(ask.db, ask.user, visit.id, line.product_id)
        text = f"{line.product_name} : pas chargé."
    else:
        if args.quantity is None:
            return asks(f"« {line.product_name} » : combien de rapportés ?")
        crm_picks.office_give_back(ask.db, ask.user, visit.id, line.product_id, args.quantity)
        text = f"{line.product_name} : {quantity(args.quantity)} rapporté au dépôt."
    return told_visit(visit, text)


def _used(ask: Asker, visit: VisitOut, args: VisitDetails) -> ToolOut:
    if args.step == "remove_used":
        usages = crm_visits.visit_detail(ask.db, visit.id).usages
        usage = choose(usages, args.article, lambda u: u.product_name, "Quel produit enlever ?")
        if isinstance(usage, ToolOut):
            return usage
        crm_visits.remove_usage(ask.db, ask.user, visit.id, usage.id)
        return told_visit(visit, f"{usage.product_name} : enlevé des produits utilisés.")
    article = _article(ask, args.article)
    if isinstance(article, ToolOut):
        return article
    if args.quantity is None:
        return asks(f"« {article.name} » : combien, en {article.unit} ?")
    data = UsageIn(product_id=article.id, quantity=args.quantity)
    crm_visits.add_office_usage(ask.db, ask.user, visit.id, data)
    return told_visit(visit, f"Produit noté : {article.name} × {quantity(args.quantity)}.")


def visit_details(ask: Asker, args: VisitDetails) -> ToolOut:
    visit = visit_named(ask, args.what, args.day, args.person)
    if isinstance(visit, ToolOut):
        return visit
    if args.step == "clock":
        return _clock(ask, visit, args)
    if args.step in ("used", "remove_used"):
        return _used(ask, visit, args)
    if args.step != "note":
        return _brought(ask, visit, args)
    if args.note is None:
        return asks("Quelle consigne écrire pour ce passage ?")
    data = VisitIn(
        day=visit.day,
        start_time=visit.start_time,
        duration_minutes=visit.duration_minutes,
        agent_ids=[a.agent_id for a in visit.agents],
        office_note=args.note,
    )
    return told_visit(crm_visits.move_visit(ask.db, ask.user, visit.id, data), "Consigne écrite.")


class UsualItem(Arguments):
    article: Words
    quantity: Figure | None = Field(default=None, gt=0, le=10**6)
    each: Rhythm | None = Field(
        default=None, description="each : à chaque passage ; week ; month : une fois par…"
    )
    remove: Yes = False


class UsualItems(Arguments):
    what: Words = Field(description="Le contrat ou le chantier. " + WHAT)
    items: Annotated[list[UsualItem], Field(min_length=1, max_length=50)] = Field(
        description="Les articles à ajouter, changer ou enlever de sa liste « À emporter »."
    )


def usual_items(ask: Asker, args: UsualItems) -> ToolOut:
    item = one_of(ask, args.what, ["contract", "project"])
    if isinstance(item, ToolOut):
        return item
    contract = item.id if item.kind == "contract" else None
    project = item.id if item.kind == "project" else None
    before = crm_picks.list_items(ask.db, contract_id=contract, project_id=project)
    now = {
        x.product_id: PickItemIn(
            product_id=x.product_id, quantity=Decimal(x.quantity), rhythm=x.rhythm
        )
        for x in before
    }
    names = {x.product_id: x.product_name for x in before}
    for wanted in args.items:
        article = _article(ask, wanted.article)
        if isinstance(article, ToolOut):
            return article
        names[article.id] = article.name
        if wanted.remove:
            now.pop(article.id, None)
            continue
        known = now.get(article.id)
        now[article.id] = PickItemIn(
            product_id=article.id,
            quantity=wanted.quantity or (known.quantity if known else Decimal(1)),
            rhythm=wanted.each or (known.rhythm if known else "each"),
        )
    data = PickItemsIn(items=list(now.values()))
    crm_picks.set_items(ask.db, ask.user, data, contract_id=contract, project_id=project)
    listed = [f"{names[k]} × {quantity(x.quantity)}" for k, x in now.items()]
    text = "Liste « À emporter » mise à jour."
    return done(ask, item.kind, item.id, text, liste=listed or "vide")
