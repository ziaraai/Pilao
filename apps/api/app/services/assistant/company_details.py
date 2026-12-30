"""The company's own pages, by the assistant (ADR-097): its identity, what it looks for, the lines
of its profile, its prices and cadences, its papers, its people, its settings. The model reads one
line for each tool. Passwords, the closing of the account and the data exports stay on the screen.
"""

from collections.abc import Callable, Sequence
from decimal import Decimal
from typing import Any, Literal

from pydantic import BaseModel, Field, ValidationError
from sqlalchemy import select

from app.db.base import Base
from app.db.models import (
    Certification,
    CompanyFact,
    CompanyPerson,
    CompanyProduct,
    CompanyReference,
    Equipment,
    HumanResource,
)
from app.domain.crm import normalize_name
from app.domain.essentials import USUAL_COMMITMENTS, usual_commitment
from app.domain.headcount import people
from app.domain.trades import TRADES
from app.schemas.assistant import ToolOut
from app.schemas.pricing import PriceUnit, RatesIn, ServiceIn, ServicesIn
from app.schemas.profile import (
    CertificationIn,
    CompanyIn,
    CompanyProductIn,
    EquipmentIn,
    FactIn,
    HumanResourceIn,
    PersonIn,
    ProfileIn,
    ReferenceIn,
)
from app.schemas.profile_prefill import AcceptItem, SuggestionOut
from app.schemas.surfaces import CadenceIn, CadencesIn
from app.services import (
    company_facts,
    headcount,
    pricing,
    profile,
    profile_prefill,
    profile_sources,
    stock_from_profile,
    surface_estimates,
)
from app.services.assistant import consent
from app.services.assistant.arguments import Arguments, Day, Figure, Maybe, Text, Words, Yes
from app.services.assistant.asker import Asker
from app.services.assistant.clients import misspelled
from app.services.assistant.facts import said, unit_price
from app.services.assistant.records import ask_for, choose

PROFILE = "/profil"
PRICES = "/profil?onglet=chiffre-affaires"
PAPERS = "/coffre-fort"
SETTINGS = "/crm/reglages"
TEAM_TAB = f"{PROFILE}?onglet=moyens"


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
    headcount: int | None = Field(
        default=None,
        ge=0,
        le=100_000,
        description="L'effectif total de l'entreprise, dit par elle.",
    )
    team_lines: Literal["same", "others"] | None = Field(
        default=None,
        description="Des lignes de l'équipe se ressemblent (`a_verifier` du profil). same : ce "
        "sont les mêmes personnes, une seule ligne reste ; others : ce sont d'autres personnes.",
    )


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


def _team_lines(ask: Asker, same: bool) -> ToolOut:
    groups = headcount.shown(ask.db, ask.org).alike
    if not groups:
        return ask_for("Aucune ligne de l'équipe ne se ressemble : il n'y a rien à réunir.")
    ids = [[line.id for line in group] for group in groups]
    if not same:
        for group_ids in ids:
            headcount.other_people(ask.db, ask.org, ask.user, group_ids)
        return write_done("Noté : ce sont d'autres personnes.", TEAM_TAB)
    stays = ", ".join(f"{x.count} {x.name}" for group in groups for x in group if x.kept)
    goes = ", ".join(f"{x.count} {x.name}" for group in groups for x in group if not x.kept)
    waits = consent.first(
        ask, f"Je garde une seule ligne : {stays}, et j'enlève {goes} ?", "team", stays, goes
    )
    if waits is not None:
        return waits
    for group_ids in ids:
        headcount.same_people(ask.db, ask.org, ask.user, group_ids)
    return write_done(f"Une seule ligne gardée : {stays}.", TEAM_TAB)


def _headcount(ask: Asker, total: int) -> ToolOut:
    waits = consent.first(
        ask, f"J'écris que l'entreprise emploie {people(total)} en tout ?", "headcount", total
    )
    if waits is not None:
        return waits
    now = headcount.set_total(ask.db, ask.org, ask.user, total)
    return write_done(f"Effectif total : {people(total)}.", TEAM_TAB, a_verifier=now.notice)


def change_company(ask: Asker, args: CompanyChange) -> ToolOut:
    if args.team_lines is not None:
        return _team_lines(ask, args.team_lines == "same")
    if args.headcount is not None:
        return _headcount(ask, args.headcount)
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
    profile.update_profile(ask.db, ask.org, ask.user, data, ask.queue)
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
    kind: Literal[
        "staff", "person", "equipment", "product", "certificate", "reference", "promise", "fact"
    ] = Field(
        description="staff : l'équipe, par métier ; person : qui encadre (responsable, "
        "suppléant, chef d'équipe) ; equipment : le matériel ; product : un produit d'entretien ; "
        "certificate : une certification ; reference : un marché déjà fait ; promise : un délai "
        "ou un niveau tenu sur tous les marchés (reprise, remplacement, renfort, déchets, bruit, "
        "ou un autre) ; fact : toute autre information."
    )
    step: Literal["add", "edit", "remove"]
    what: Words | None = Field(default=None, description="edit, remove : la ligne.")
    name: Words | None = Field(
        default=None, description="Le métier, la personne, le matériel, le client, le sujet…"
    )
    count: int | None = Field(default=None, ge=0, le=100_000, description="Combien.")
    category: Words | None = Field(default=None, description="Du matériel.")
    details: Text | None = Field(
        default=None, description="promise, fact : ce qui est dit (« 24 heures »)."
    )
    contracts: Words | None = Field(default=None, description="staff : « 8 CDI, 2 CDD ».")
    role: Literal["site_manager", "deputy", "team_leader", "other"] | None = Field(
        default=None,
        description="person : site_manager : responsable de chantier ; deputy : suppléant ; "
        "team_leader : chef d'équipe.",
    )
    job_title: Words | None = None
    years_total: int | None = Field(default=None, ge=0, le=70, description="Son expérience.")
    years_company: int | None = Field(default=None, ge=0, le=70, description="Dont ici.")
    diplomas: Text | None = None
    worksites: Text | None = Field(default=None, description="Ses chantiers.")
    agreed: Maybe = Field(
        default=None, description="true : cette personne accepte d'être nommée à un acheteur."
    )
    brand: Words | None = None
    model: Words | None = Field(default=None, description="Le modèle, ou la référence du produit.")
    noise_db: int | None = Field(default=None, ge=0, le=140)
    checked_on: Day | None = Field(default=None, description="La dernière vérification.")
    owned: Literal["owned", "rented"] | None = None
    usage: Words | None = Field(default=None, description="À quoi sert le produit.")
    standard: Words | None = Field(default=None, description="Sa norme, son écolabel.")
    surface_m2: int | None = Field(default=None, ge=0, le=10**8)
    sector: Words | None = Field(default=None, description="« Scolaire », « Bureaux »…")
    contact: Words | None = Field(default=None, description="Qui appeler chez le client.")
    may_be_cited: Literal["yes", "no"] | None = Field(
        default=None, description="Le client accepte d'être cité, ou refuse ; seulement si dit."
    )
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
        {
            "name": "qualification",
            "count": "count",
            "contracts": "status",
            "details": "description",
        },
        "dans l'équipe",
        "moyens",
    ),
    "equipment": (
        Equipment,
        EquipmentIn,
        {
            "name": "name",
            "count": "quantity",
            "category": "category",
            "brand": "brand",
            "model": "model",
            "noise_db": "noise_db",
            "checked_on": "last_check_on",
            "owned": "ownership",
        },
        "dans le matériel",
        "moyens",
    ),
    "person": (
        CompanyPerson,
        PersonIn,
        {
            "name": "name",
            "role": "role",
            "job_title": "job_title",
            "years_total": "years_total",
            "years_company": "years_company",
            "diplomas": "diplomas",
            "worksites": "worksites",
            "agreed": "agreed",
        },
        "dans l'encadrement",
        "moyens",
    ),
    "product": (
        CompanyProduct,
        CompanyProductIn,
        {
            "name": "name",
            "brand": "brand",
            "model": "model",
            "usage": "usage",
            "standard": "standard",
        },
        "dans les produits",
        "moyens",
    ),
    "promise": (
        CompanyFact,
        FactIn,
        {"name": "label", "details": "value"},
        "dans les engagements",
        "engagements",
    ),
    "fact": (
        CompanyFact,
        FactIn,
        {"name": "label", "details": "value"},
        "dans les autres informations",
        "engagements",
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
            "surface_m2": "surface_m2",
            "sector": "sector",
            "contact": "contact",
            "may_be_cited": "citation",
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
    "role": "son rôle : responsable de chantier, suppléant ou chef d'équipe",
    "label": "le sujet",
    "value": "ce que l'entreprise en dit",
}
# a promise and another fact share their table: the kind tells them apart
_FACTS = {"promise": "commitment", "fact": "other"}


def _label(row: Any) -> str:
    if isinstance(row, CompanyReference):
        return f"{row.client_name} : {row.title}"
    if isinstance(row, CompanyFact):
        return str(row.label)
    return str(row.qualification if isinstance(row, HumanResource) else row.name)


def _promise(ask: Asker, args: ProfileLine, key: str, screen: str) -> ToolOut:
    label = USUAL_COMMITMENTS[key].label
    if args.step == "remove":
        waits = consent.first(ask, f"J'enlève l'engagement « {label} » ?", "promise", key)
        if waits is not None:
            return waits
        company_facts.commit_to(ask.db, ask.user, key, None)
        return write_done(f"« {label} » n'est plus dans les engagements.", screen)
    if not args.details:
        return ask_for(f"« {label} » : quel délai ou quel niveau tenez-vous ?")
    company_facts.commit_to(ask.db, ask.user, key, args.details)
    return write_done(f"{label} : {args.details}.", screen)


def _agreement(ask: Asker, args: ProfileLine, name: str) -> ToolOut | None:
    """A person named to a buyer: whoever is at the screen says they agreed."""
    if not args.agreed:
        return None
    question = f"{name} vous a donné son accord : son nom et son CV peuvent aller à un acheteur ?"
    return consent.first(ask, question, "agreed", name)


def profile_line(ask: Asker, args: ProfileLine) -> ToolOut:
    model, form, names, where, tab = _LINES[args.kind]
    screen = f"{PROFILE}?onglet={tab}"
    rows = list(ask.db.scalars(select(model).order_by(model.created_at)))  # type: ignore[attr-defined]
    given = _given(args, names)
    if args.kind in _FACTS:
        given["kind"] = _FACTS[args.kind]
        rows = [r for r in rows if r.kind == given["kind"]]  # type: ignore[attr-defined]
    if args.kind == "promise":
        key = usual_commitment(args.what or args.name or "")
        if key is not None:
            return _promise(ask, args, key, screen)
        rows = [r for r in rows if r.key is None]  # type: ignore[attr-defined]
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
        waits = _agreement(ask, args, args.name or "")
        if waits is not None:
            return waits
        made = profile.add_item(ask.db, ask.org, ask.user, model, data)
        return write_done(f"Ajouté {where} : {_label(made)}.", screen)
    row = choose(rows, args.what or args.name, _label, f"Quelle ligne {where} ?")
    if isinstance(row, ToolOut):
        return row
    label = _label(row)
    if args.step == "remove":
        waits = consent.first(ask, f"J'enlève « {label} » {where} ?", "profile", row.id)  # type: ignore[attr-defined]
        if waits is not None:
            return waits
        profile.delete_item(ask.db, ask.org, ask.user, row)
        return write_done(f"« {label} » n'est plus {where}.", screen)
    if args.what is None:  # its name only said which one
        given.pop(names["name"], None)
    if not given.keys() - {"kind"}:
        return ask_for(f"Que faut-il changer sur « {label} » ?")
    kept = {f: getattr(row, f) for f in form.model_fields}
    try:
        data = form(**kept | given)
    except ValidationError as exc:
        return misspelled(exc)
    waits = _agreement(ask, args, label)
    if waits is not None:
        return waits
    profile.change_item(ask.db, ask.org, ask.user, row, data)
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


# ---------- the profile and the CRM (ADR-099) ------------------------------------------------


class ProfileAndCrm(Arguments):
    step: Literal["list", "accept", "dismiss", "again", "to_stock"] = Field(
        description="list ; accept : reprendre dans le profil ce que le CRM a déjà ; dismiss : ne "
        "pas reprendre ; again : proposer de nouveau ce qui a été écarté ; to_stock : mettre dans "
        "le stock les machines et les produits du profil."
    )
    which: list[Words] = Field(default_factory=list, max_length=30, description="Les lignes.")
    everything: Yes = Field(default=False, description="true : toutes.")


_CRM_KINDS = {
    "staff": "l'équipe",
    "equipment": "le matériel",
    "product": "les produits",
    "reference": "les références",
}


def _picked[T](
    rows: Sequence[T], args: ProfileAndCrm, name: Callable[[T], str]
) -> list[T] | ToolOut:
    if args.everything:
        return list(rows)
    chosen: list[T] = []
    for words in args.which:
        found = choose(rows, words, name, f"« {words} » : quelle ligne ?")
        if isinstance(found, ToolOut):
            return found
        chosen.append(found)
    return chosen or ask_for("Quelles lignes ?", choix=[name(r) for r in rows][:20])


def profile_and_crm(ask: Asker, args: ProfileAndCrm) -> ToolOut:
    if args.step == "to_stock":
        lines = _picked(stock_from_profile.profile_lines(ask.db), args, lambda line: line.name)
        if isinstance(lines, ToolOut):
            return lines
        stock_from_profile.take_lines(ask.db, ask.org, ask.user, [line.id for line in lines])
        return write_done(f"{len(lines)} ligne(s) du profil dans le stock.", "/crm/stock")
    if args.step == "again":
        profile_sources.propose_again(ask.db)
    found = profile_sources.proposals(ask.db)
    if args.step in ("list", "again"):
        told = [
            said(
                nom=p.title,
                pour=_CRM_KINDS[p.kind],
                detail=p.detail,
                deja_dans_le_profil="oui : la ligne sera reliée" if p.existing else None,
            )
            for p in found.items[:30]
        ]
        to_stock = [
            said(nom=line.name, detail=line.detail)
            for line in stock_from_profile.profile_lines(ask.db)[:30]
        ]
        facts = said(
            ecartees=found.dismissed or None,
            agents_sans_metier=found.agents_without_qualification or None,
        )
        return ToolOut(
            ok=True,
            facts={"a_reprendre_dans_le_profil": told, "a_reprendre_dans_le_stock": to_stock}
            | facts,
            open=PROFILE,
        )
    chosen = _picked(found.items, args, lambda p: p.title)
    if isinstance(chosen, ToolOut):
        return chosen
    sources = [p.source for p in chosen]
    if args.step == "dismiss":
        profile_sources.dismiss(ask.db, ask.user, sources)
        return write_done(f"{len(sources)} ligne(s) écartée(s).", PROFILE)
    profile_sources.accept(ask.db, ask.org, ask.user, sources)
    return write_done(f"{len(sources)} ligne(s) du CRM reprise(s) dans le profil.", PROFILE)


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
