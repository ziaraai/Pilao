"""The company's own pages, by the assistant (ADR-097): its identity, what it looks for, the lines
of its profile, its prices and cadences, its papers, its people, its settings. The model reads one
line for each tool. Passwords, the closing of the account and the data exports stay on the screen.
"""

from decimal import Decimal
from typing import Any, Literal

from pydantic import BaseModel, Field, ValidationError
from sqlalchemy import select

from app.db.base import Base
from app.db.models import (
    Certification,
    CompanyReference,
    Equipment,
    HumanResource,
)
from app.domain.crm import normalize_name
from app.domain.trades import TRADES
from app.schemas.assistant import ToolOut
from app.schemas.pricing import PriceUnit, RatesIn, ServiceIn, ServicesIn
from app.schemas.profile import (
    CertificationIn,
    CompanyIn,
    EquipmentIn,
    HumanResourceIn,
    ProfileIn,
    ReferenceIn,
)
from app.schemas.profile_prefill import AcceptItem, SuggestionOut
from app.schemas.surfaces import CadenceIn, CadencesIn
from app.services import (
    pricing,
    profile,
    profile_prefill,
    surface_estimates,
)
from app.services.assistant import consent
from app.services.assistant.arguments import Arguments, Day, Figure, Text, Words, Yes
from app.services.assistant.asker import Asker
from app.services.assistant.clients import misspelled
from app.services.assistant.facts import said, unit_price
from app.services.assistant.records import ask_for, choose

PROFILE = "/profil"
PRICES = "/profil?onglet=chiffre-affaires"
PAPERS = "/coffre-fort"
SETTINGS = "/crm/reglages"


def write_done(text: str, screen: str, **facts: Any) -> ToolOut:
    return ToolOut(ok=True, facts=said(fait=text, **facts), open=screen)


def _given(args: BaseModel, names: dict[str, str]) -> dict[str, Any]:
    """The fields said, under the names of the page's form."""
    values = {field: getattr(args, name) for name, field in names.items()}
    return {field: value for field, value in values.items() if value is not None}


# ---------- the company: its identity, what it looks for ------------------------------------


class CompanyChange(Arguments):
    name: Words | None = None
    legal_form: Words | None = Field(default=None, description="« SAS », « EURL »…")
    address: Words | None = Field(default=None, description="Numéro et rue.")
    postal_code: Words | None = None
    city: Words | None = None
    phone: Words | None = None
    email: Words | None = None
    signatory: Words | None = Field(default=None, description="Qui signe les offres.")
    role: Words | None = Field(default=None, description="Sa fonction.")


_IDENTITY = {
    "name": "name",
    "legal_form": "legal_form",
    "address": "address_line",
    "postal_code": "postal_code",
    "city": "city",
    "phone": "phone",
    "email": "contact_email",
    "signatory": "signatory_name",
    "role": "signatory_role",
}


def change_company(ask: Asker, args: CompanyChange) -> ToolOut:
    changes = _given(args, _IDENTITY)
    if not changes:
        return ask_for("Que faut-il changer dans l'identité de l'entreprise ?")
    kept = {f: getattr(ask.org, f) for f in CompanyIn.model_fields}
    try:
        data = CompanyIn(**kept | changes)
    except ValidationError as exc:
        return misspelled(exc)
    told = ", ".join(str(v) for v in changes.values())
    waits = consent.first(ask, f"J'écris dans l'identité de l'entreprise : {told} ?", "org", told)
    if waits is not None:
        return waits
    profile.update_company(ask.db, ask.org, ask.user.id, data)
    return write_done("Identité de l'entreprise mise à jour.", f"{PROFILE}?onglet=identite")


class SearchChange(Arguments):
    add_trades: list[Words] = Field(default_factory=list, max_length=10, description="Métiers.")
    add_keywords: list[Words] = Field(
        default_factory=list, max_length=20, description="Mots des annonces à garder."
    )
    add_excluded: list[Words] = Field(
        default_factory=list, max_length=20, description="Mots des annonces à écarter."
    )
    add_departments: list[Words] = Field(
        default_factory=list, max_length=101, description="« 69 », « 2A »."
    )
    add_cpv: list[Words] = Field(default_factory=list, max_length=20, description="Codes CPV.")
    remove: list[Words] = Field(
        default_factory=list, max_length=40, description="Ce qu'il faut enlever de ces listes."
    )
    max_distance_km: int | None = Field(default=None, ge=1, le=1500)
    min_amount_euros: Figure | None = Field(default=None, ge=0, le=10**9)
    max_amount_euros: Figure | None = Field(default=None, ge=0, le=10**9)
    alert_from_score: int | None = Field(default=None, ge=0, le=100)
    revenue_euros: list[Figure] = Field(
        default_factory=list,
        max_length=3,
        description="Le chiffre d'affaires des trois dernières années, la plus récente d'abord.",
    )


_ADDED = {
    "add_trades": "trades",
    "add_keywords": "keywords_include",
    "add_excluded": "keywords_exclude",
    "add_departments": "departments",
    "add_cpv": "cpv_codes",
}


def _trade(words: str) -> str | ToolOut:
    found = choose(list(TRADES.values()), words, lambda t: t.label, f"« {words} » : quel métier ?")
    return found if isinstance(found, ToolOut) else found.code


def change_search(ask: Asker, args: SearchChange) -> ToolOut:
    own = profile.get_or_create_profile(ask.db, ask.org)
    fields = set(ProfileIn.model_fields) - {"apply_trade_defaults"}
    values: dict[str, Any] = {f: getattr(own, f) for f in fields}
    gone = {normalize_name(w) for w in args.remove}
    for name in _ADDED.values():
        labels = TRADES if name == "trades" else {}
        values[name] = [
            v
            for v in values[name]
            if normalize_name(labels[v].label if v in labels else v) not in gone
        ]
    for given, name in _ADDED.items():
        for words in getattr(args, given):
            value: str | ToolOut = _trade(words) if name == "trades" else words
            if isinstance(value, ToolOut):
                return value
            values[name] = [*values[name], value]
    values |= said(
        max_distance_km=args.max_distance_km,
        min_amount_cents=cents_of(args.min_amount_euros),
        max_amount_cents=cents_of(args.max_amount_euros),
        min_score_alert=args.alert_from_score,
    )
    for rank, amount in enumerate(args.revenue_euros, start=1):
        values[f"revenue_y{rank}_cents"] = cents_of(amount)
    try:
        data = ProfileIn(**values, apply_trade_defaults=bool(args.add_trades))
    except ValidationError as exc:
        return misspelled(exc)
    profile.update_profile(ask.db, ask.org, ask.user.id, data, ask.queue)
    return write_done(
        "Recherche mise à jour : les annonces sont notées de nouveau.",
        f"{PROFILE}?onglet=veille",
        metiers=[TRADES[t].label for t in own.trades if t in TRADES],
        departements=own.departments,
        mots=own.keywords_include,
        mots_ecartes=own.keywords_exclude,
    )


def cents_of(amount: Decimal | None) -> int | None:
    return None if amount is None else round(amount * 100)


# ---------- a line of the profile ------------------------------------------------------------


class ProfileLine(Arguments):
    kind: Literal["staff", "equipment", "certificate", "reference"] = Field(
        description="staff : l'équipe, par métier ; equipment : le matériel ; certificate : une "
        "certification ; reference : un marché déjà fait."
    )
    step: Literal["add", "edit", "remove"]
    what: Words | None = Field(default=None, description="edit, remove : la ligne.")
    name: Words | None = Field(
        default=None, description="Le métier, le matériel, la certification, le client."
    )
    count: int | None = Field(default=None, ge=0, le=100_000, description="Combien.")
    category: Words | None = Field(default=None, description="Du matériel.")
    details: Text | None = None
    number: Words | None = Field(default=None, description="De la certification.")
    until: Day | None = Field(default=None, description="Sa date de fin. AAAA-MM-JJ")
    title: Words | None = Field(default=None, description="L'objet du marché.")
    client_type: Literal["public", "private"] | None = None
    place: Words | None = Field(default=None, description="La ville.")
    department: Words | None = None
    amount_euros: Figure | None = Field(default=None, ge=0, le=10**10)
    year: int | None = Field(default=None, ge=1950, le=2100)
    months: int | None = Field(default=None, ge=0, le=1200, description="La durée.")


_LINES: dict[str, tuple[type[Base], type[BaseModel], dict[str, str], str, str]] = {
    "staff": (
        HumanResource,
        HumanResourceIn,
        {"name": "qualification", "count": "count", "details": "description"},
        "dans l'équipe",
        "moyens",
    ),
    "equipment": (
        Equipment,
        EquipmentIn,
        {"name": "name", "count": "quantity", "category": "category"},
        "dans le matériel",
        "moyens",
    ),
    "certificate": (
        Certification,
        CertificationIn,
        {"name": "name", "number": "number", "until": "valid_until"},
        "dans les certifications",
        "certifications",
    ),
    "reference": (
        CompanyReference,
        ReferenceIn,
        {
            "name": "client_name",
            "title": "title",
            "client_type": "client_type",
            "place": "location",
            "department": "department",
            "year": "year",
            "months": "duration_months",
            "details": "description",
        },
        "dans les références",
        "references",
    ),
}
_NEEDED = {
    "qualification": "le métier",
    "count": "combien de personnes",
    "name": "le nom",
    "client_name": "le client",
    "title": "l'objet du marché",
    "client_type": "un client public ou privé",
}


def _label(row: Any) -> str:
    if isinstance(row, CompanyReference):
        return f"{row.client_name} : {row.title}"
    return str(row.qualification if isinstance(row, HumanResource) else row.name)


def profile_line(ask: Asker, args: ProfileLine) -> ToolOut:
    model, form, names, where, tab = _LINES[args.kind]
    screen = f"{PROFILE}?onglet={tab}"
    rows = list(ask.db.scalars(select(model).order_by(model.created_at)))  # type: ignore[attr-defined]
    given = _given(args, names)
    if args.kind == "reference" and args.amount_euros is not None:
        given["amount_cents"] = cents_of(args.amount_euros)
    if args.step == "add":
        missing = [
            label
            for field, label in _NEEDED.items()
            if _required(form, field) and field not in given
        ]
        if missing:
            return ask_for(f"Pour l'ajouter {where}, il me faut : {', '.join(missing)}.")
        same = [r for r in rows if normalize_name(_label(r)) == normalize_name(args.name or "")]
        if same:
            return ask_for(f"« {_label(same[0])} » est déjà {where} : faut-il changer sa ligne ?")
        try:
            data = form(**given)
        except ValidationError as exc:
            return misspelled(exc)
        made = profile.add_item(ask.db, ask.org, ask.user.id, model, data)
        return write_done(f"Ajouté {where} : {_label(made)}.", screen)
    row = choose(rows, args.what or args.name, _label, f"Quelle ligne {where} ?")
    if isinstance(row, ToolOut):
        return row
    label = _label(row)
    if args.step == "remove":
        waits = consent.first(ask, f"J'enlève « {label} » {where} ?", "profile", row.id)  # type: ignore[attr-defined]
        if waits is not None:
            return waits
        profile.delete_item(ask.db, ask.org, ask.user.id, row)
        return write_done(f"« {label} » n'est plus {where}.", screen)
    if args.what is None:  # its name only said which one
        given.pop(names["name"], None)
    if not given:
        return ask_for(f"Que faut-il changer sur « {label} » ?")
    kept = {f: getattr(row, f) for f in form.model_fields}
    try:
        data = form(**kept | given)
    except ValidationError as exc:
        return misspelled(exc)
    profile.change_item(ask.db, ask.org, ask.user.id, row, data)
    return write_done(f"Ligne corrigée {where} : {_label(row)}.", screen)


def _required(form: type[BaseModel], field: str) -> bool:
    return field in form.model_fields and form.model_fields[field].is_required()


# ---------- what the company's own documents propose (US-1.6) --------------------------------


class Proposals(Arguments):
    step: Literal["read", "list", "accept", "dismiss"] = Field(
        description="read : relire les anciens mémoires pour remplir le profil ; list ; accept ; "
        "dismiss : écarter."
    )
    which: list[Words] = Field(
        default_factory=list, max_length=30, description="Les propositions dont on parle."
    )
    everything: Yes = Field(default=False, description="true : toutes.")
    count: int | None = Field(default=None, ge=0, le=100_000, description="S'il manque.")
    title: Words | None = Field(default=None, description="L'objet du marché, s'il manque.")
    client_type: Literal["public", "private"] | None = None


def _proposed(item: SuggestionOut) -> str:
    names = ("qualification", "client_name", "name")
    return next(str(item.data[n]) for n in names if item.data.get(n))


def profile_proposals(ask: Asker, args: Proposals) -> ToolOut:
    if args.step == "read":
        profile_prefill.request_read(ask.db, ask.org, ask.queue, ask.user.id)
        return write_done("Pilao relit vos documents : une à deux minutes.", PROFILE)
    items = profile_prefill.list_suggestions(ask.db, ask.org).items
    if args.step == "list":
        told = [
            said(
                nom=_proposed(i),
                nombre=i.data.get("count") or i.data.get("quantity"),
                il_manque=[_NEEDED.get(m, m) for m in i.missing] or None,
                document=i.document_title,
                page=i.page,
            )
            for i in items[:30]
        ]
        return ToolOut(ok=True, facts={"propositions": told}, open=PROFILE)
    chosen = items if args.everything else []
    for words in args.which:
        found = choose(items, words, _proposed, f"« {words} » : quelle proposition ?")
        if isinstance(found, ToolOut):
            return found
        chosen.append(found)
    if not chosen:
        return ask_for("Quelles propositions ?", choix=[_proposed(i) for i in items][:20])
    if args.step == "dismiss":
        for item in chosen:
            profile_prefill.dismiss(ask.db, item.id)
        return write_done(f"{len(chosen)} proposition(s) écartée(s).", PROFILE)
    more = said(count=args.count, title=args.title, client_type=args.client_type)
    if len(chosen) > 1:  # one answer completes one line
        more = {}
    data = [AcceptItem(id=i.id, data=i.data | more) for i in chosen]
    out = profile_prefill.accept(ask.db, ask.org, ask.user.id, data)
    names = {i.id: _proposed(i) for i in chosen}
    short = [f"{names[e.id]}. {e.message}" for e in out.errors]
    if not out.created:
        return ask_for(short)
    return write_done(
        f"{out.created} ligne(s) ajoutée(s) au profil.", PROFILE, a_completer=short or None
    )


# ---------- the prices ------------------------------------------------------------------------


class ServiceSaid(Arguments):
    name: Words
    unit: PriceUnit | None = None
    price_euros: Figure | None = Field(default=None, ge=0, le=10**6, description="HT, dicté.")
    cost_euros: Figure | None = Field(default=None, ge=0, le=10**6, description="Son coût.")
    description: Text | None = None
    remove: Yes = False


class CadenceSaid(Arguments):
    kind: Words = Field(description="Le type de local : « Bureaux ».")
    m2_per_hour: Figure | None = Field(default=None, gt=0, le=100_000)
    remove: Yes = False


class PriceChanges(Arguments):
    services: list[ServiceSaid] = Field(
        default_factory=list, max_length=50, description="« Ma liste de prix »."
    )
    cadences: list[CadenceSaid] = Field(
        default_factory=list, max_length=30, description="« Mes cadences »."
    )
    hourly_rate_euros: Figure | None = Field(default=None, gt=0, le=1000)
    labour_cost_euros: Figure | None = Field(
        default=None,
        gt=0,
        le=1000,
        description="Le coût d'une heure de travail, charges comprises.",
    )
    night_percent: int | None = Field(default=None, ge=0, le=300)
    sunday_percent: int | None = Field(default=None, ge=0, le=300)
    holiday_percent: int | None = Field(default=None, ge=0, le=300)


def _unsaid(ask: Asker, args: PriceChanges) -> str | None:
    """A price the person did not say: asked again, never the model's own."""
    for s in args.services:
        for amount in (s.price_euros, s.cost_euros):
            if amount is not None and ask.told(amount) is None:
                return f"« {s.name} » : à quel prix, exactement ?"
    for c in args.cadences:
        if c.m2_per_hour is not None and ask.told(c.m2_per_hour) is None:
            return f"« {c.kind} » : combien de m² par heure, exactement ?"
    rates = (
        args.hourly_rate_euros,
        args.labour_cost_euros,
        args.night_percent,
        args.sunday_percent,
        args.holiday_percent,
    )
    if any(r is not None and ask.told(Decimal(r)) is None for r in rates):
        return "Quel taux, exactement ?"
    return None


def _services(ask: Asker, args: PriceChanges) -> list[ServiceIn] | ToolOut:
    kept = pricing.services_out(ask.db, ask.org.id)
    rows = [ServiceIn(**s.model_dump(include=set(ServiceIn.model_fields))) for s in kept]
    for s in args.services:
        at = next(
            (i for i, r in enumerate(rows) if normalize_name(r.name) == normalize_name(s.name)),
            None,
        )
        if s.remove:
            if at is None:
                question = f"« {s.name} » n'est pas dans la liste : quelle prestation enlever ?"
                return ask_for(question, choix=[r.name for r in rows][:20])
            rows.pop(at)
            continue
        given = said(
            unit=s.unit,
            price_cents=cents_of(s.price_euros),
            cost_cents=cents_of(s.cost_euros),
            description=s.description,
        )
        if at is not None:
            rows[at] = ServiceIn(**rows[at].model_dump() | given)
        elif s.unit is None or s.price_euros is None:
            return ask_for(f"« {s.name} » : à quel prix, et par quoi (m², heure, forfait…) ?")
        else:
            rows.append(ServiceIn(name=s.name, **given))
    return rows


def _cadences(ask: Asker, args: PriceChanges) -> list[CadenceIn] | ToolOut:
    kept = surface_estimates.cadences_out(ask.db, ask.org.id)
    rows = [CadenceIn(name=c.name, m2_per_hour=Decimal(c.m2_per_hour)) for c in kept]
    for c in args.cadences:
        rest = [r for r in rows if normalize_name(r.name) != normalize_name(c.kind)]
        if c.remove:
            if len(rest) == len(rows):
                question = f"« {c.kind} » n'est pas dans « Mes cadences » : laquelle enlever ?"
                return ask_for(question, choix=[r.name for r in rows][:20])
            rows = rest
        elif c.m2_per_hour is None:
            return ask_for(f"« {c.kind} » : combien de m² par heure ?")
        else:
            rows = [*rest, CadenceIn(name=c.kind, m2_per_hour=c.m2_per_hour)]
    return rows


def change_prices(ask: Asker, args: PriceChanges) -> ToolOut:
    unsaid = _unsaid(ask, args)
    if unsaid is not None:
        return ask_for(unsaid)
    services = _services(ask, args)
    if isinstance(services, ToolOut):
        return services
    cadences = _cadences(ask, args)
    if isinstance(cadences, ToolOut):
        return cadences
    gone = [s.name for s in args.services if s.remove] + [c.kind for c in args.cadences if c.remove]
    if gone:
        waits = consent.first(ask, f"J'enlève {', '.join(gone)} ?", "prices", *gone)
        if waits is not None:
            return waits
    rates = said(
        hourly_rate_cents=cents_of(args.hourly_rate_euros),
        labour_cost_cents=cents_of(args.labour_cost_euros),
        night_pct=args.night_percent,
        sunday_pct=args.sunday_percent,
        holiday_pct=args.holiday_percent,
    )
    if not (args.services or args.cadences or rates):
        return ask_for("Quel prix, quelle cadence ou quel taux ?")
    if args.services:
        pricing.save_services(ask.db, ask.user, ask.org.id, ServicesIn(services=services))
    if args.cadences:
        data = CadencesIn(cadences=cadences)
        surface_estimates.save_cadences(ask.db, ask.user, ask.org.id, data)
    if rates:
        kept = pricing.rates_out(ask.db, ask.org.id).model_dump()
        pricing.save_rates(ask.db, ask.user, ask.org.id, RatesIn(**kept | rates))
    return write_done(
        "C'est enregistré dans vos prix.",
        PRICES,
        prestations=(
            [f"{s.name} : {unit_price(s.price_cents, s.unit)}" for s in services][:20]
            if args.services
            else None
        ),
        cadences=(
            [f"{c.name} : {c.m2_per_hour} m² par heure" for c in cadences][:20]
            if args.cadences
            else None
        ),
    )
