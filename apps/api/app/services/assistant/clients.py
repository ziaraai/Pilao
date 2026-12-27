"""A client created or completed for the person (ADR-077): the registry gives the SIRET and the
address, a public buyer or a person goes without; the same client is never made twice, and
nothing is made up: what is missing is asked."""

import re
import uuid
from typing import Any

from pydantic import ValidationError
from sqlalchemy import select

from app.db.models import CrmClient, CrmContact
from app.domain.company_names import bare, looks_public
from app.domain.crm import matches, normalize_name
from app.integrations.recherche_entreprises import CompanyInfo, CompanyLookupUnavailable
from app.schemas.assistant import CardOut, ToolOut
from app.schemas.auth import siret_ok
from app.schemas.crm import ClientIn, ClientKind, ContactIn, NoteIn
from app.services import crm_clients as svc
from app.services.assistant import arguments as arg
from app.services.assistant import consent
from app.services.assistant.asker import Asker
from app.services.assistant.facts import said
from app.services.assistant.records import doubt, pick
from app.services.crm_search import CLIENT_KINDS

FILLED = "Rempli avec le registre des entreprises (SIRET et adresse)."
_WITHOUT = "Créé sans SIRET : "
_LABELS = {"email": "l'adresse e-mail", "phone": "le téléphone", "contact_email": "l'e-mail"}


def ask_for(what: str, **more: Any) -> ToolOut:
    return ToolOut(ok=False, facts={"a_demander": what, **more})


def client_card(client: CrmClient) -> CardOut:
    detail = " · ".join(x for x in (CLIENT_KINDS[client.kind], client.city) if x)
    return CardOut(
        kind="client",
        id=client.id,
        title=client.name,
        detail=detail,
        href=f"/crm/clients/{client.id}",
    )


def _done(ask: Asker, client_id: uuid.UUID, **more: Any) -> ToolOut:
    client = svc.get_client(ask.db, client_id)
    shown = client_card(client)
    facts = said(
        client=client.name,
        type=CLIENT_KINDS[client.kind],
        siret=client.siret,
        adresse=" ".join(x for x in (client.address_line, client.postal_code, client.city) if x),
        telephone=client.phone,
        email=client.email,
        **more,
    )
    return ToolOut(ok=True, facts=facts, open=shown.href, cards=[shown])


def to_check(ask: Asker, given: dict[str, str | None]) -> list[str] | None:
    """What was heard letter by letter and is not word for word in what the person said: an
    address or a number is read again, never trusted."""
    texts = " ".join(ask.said).casefold()
    digits = re.sub(r"\D", "", texts)
    out = []
    for name, value in given.items():
        if value is None:
            continue
        plain = re.sub(r"\D", "", value)
        known = value.casefold() in texts if "@" in value else plain and plain in digits
        if not known:
            out.append(f"{_LABELS[name]} : {value}")
    return out or None


def misspelled(exc: ValidationError) -> ToolOut:
    fields = {str(e["loc"][0]) for e in exc.errors() if e["loc"]}
    if not fields:  # the form as a whole: its own sentence
        return ask_for(str(exc.errors()[0]["msg"]).removeprefix("Value error, "))
    names = {
        "email": "l'adresse e-mail",
        "contact_email": "l'adresse e-mail",
        "siret": "le SIRET",
        "vat_number": "le numéro de TVA",
        "phone": "le téléphone",
        "postal_code": "le code postal",
        "department": "le département",
        "departments": "le département (« 69 »)",
        "iban": "l'IBAN",
        "bic": "le BIC",
    }
    wrong = ", ".join(names.get(f, f) for f in sorted(fields))
    return ask_for(f"C'est mal écrit : {wrong}. Pouvez-vous le redire ?")


# ---------- the one asked for: here already, or in the registry ------------------------------


def _siret(text: str) -> str | None:
    digits = re.sub(r"\D", "", text)
    return digits if siret_ok(digits) else None


def _here(ask: Asker, siret: str | None, name: str | None) -> CrmClient | None:
    """The client of this SIRET, or of this very name."""
    live = select(CrmClient).where(CrmClient.archived_at.is_(None))
    if siret is not None:
        found = ask.db.scalars(live.where(CrmClient.siret == siret)).first()
        if found is not None:
            return found
    if name is None:
        return None
    same = [c for c in ask.db.scalars(live) if normalize_name(c.name) == normalize_name(name)]
    return next((c for c in same if siret is None or c.siret is None), None)


def alike(ask: Asker, name: str) -> list[CrmClient]:
    """« Dupont » when « Dupont SA » is a client already."""
    known = ask.db.scalars(select(CrmClient).where(CrmClient.archived_at.is_(None)))
    return [c for c in known if bare(c.name) == bare(name) or matches(bare(name), [c.name])][:5]


def _choices(found: list[CompanyInfo]) -> list[dict[str, Any]]:
    return [said(nom=c.name, ville=c.city, code_postal=c.postal_code, siret=c.siret) for c in found]


def _registry(
    ask: Asker, name: str, city: str | None
) -> tuple[CompanyInfo | None, list[CompanyInfo]]:
    """The company of the registry with this name, else those that hold its words."""
    asked = f"{name} {city}" if city and not matches(city, [name]) else name
    listed = ask.means.directory.search_companies(asked, limit=8)
    live = [c for c in listed if c.is_active is not False]
    if city:
        near = [c for c in live if matches(city, [c.city, c.name])]
        live = near or live
    same = [c for c in live if bare(c.name) == bare(name)]
    if len(same) == 1:
        return same[0], []
    return None, same or [c for c in live if matches(bare(name), [c.name])]


def _kind(args: arg.NewClient, found: CompanyInfo | None) -> ClientKind:
    if found is not None and (found.legal_form or "").startswith("7"):
        return "public"
    if args.kind is not None:
        return args.kind
    return "public" if args.name and looks_public(args.name) else "company"


def create_client(ask: Asker, args: arg.NewClient) -> ToolOut:
    if args.name is None and args.siret is None:
        return ask_for("Quel client : son nom, ou son SIRET ?")
    siret = None
    if args.siret is not None:
        siret = _siret(args.siret)
        if siret is None:
            return ask_for(
                "Ce SIRET n'est pas bon : il a 14 chiffres. Pouvez-vous le redire ?",
                entendu=args.siret,
            )
    known = _here(ask, siret, None if args.another else args.name)
    if known is not None:
        return _done(ask, known.id, deja_la="Ce client existe déjà : sa fiche est ouverte.")
    if args.name is not None and siret is None and not args.another:
        close = alike(ask, args.name)
        if close:
            return ToolOut(
                ok=False,
                facts={
                    "a_demander": f"{close[0].name} est déjà dans vos clients : c'est ce client, "
                    "ou un autre à créer (another) ?",
                    "clients": [c.name for c in close],
                },
                cards=[client_card(c) for c in close],
            )
    found: CompanyInfo | None = None
    several: list[CompanyInfo] = []
    source = "vous n'avez pas donné de SIRET, à compléter plus tard sur sa fiche."
    try:
        if siret is not None:
            found = ask.means.directory.lookup_siret(siret)
            if found is None and args.name is None:
                return ask_for("Le registre ne connaît pas ce SIRET : quel est le nom du client ?")
        elif args.name is not None and args.kind != "individual" and not args.not_in_registry:
            found, several = _registry(ask, args.name, args.city)
            source = "le registre des entreprises n'a personne de ce nom."
    except CompanyLookupUnavailable:
        if args.name is None:
            return ask_for(
                "Le registre des entreprises ne répond pas : quel est le nom du client ?"
            )
        source = "le registre des entreprises ne répond pas."
    if several:
        return ask_for(
            "Le registre des entreprises en a plusieurs : laquelle (son SIRET) ? Ou aucune "
            "(not_in_registry) ?",
            registre=_choices(several),
        )
    if found is not None:
        known = _here(ask, found.siret, None)
        if known is not None:
            return _done(ask, known.id, deja_la="Ce client existe déjà : sa fiche est ouverte.")
    try:
        data = ClientIn(
            kind=_kind(args, found),
            name=(found.name if found is not None else "") or args.name or "",
            siret=found.siret if found is not None else siret,
            address_line=args.address or (found.address_line if found is not None else None),
            postal_code=args.postal_code or (found.postal_code if found is not None else None),
            city=args.city or (found.city if found is not None else None),
            phone=args.phone,
            email=args.email,
        )
        contact = ContactIn(name=args.contact_name) if args.contact_name else None
    except ValidationError as exc:
        return misspelled(exc)
    made = svc.create_client(ask.db, ask.user, data)
    if contact is not None:
        svc.add_contact(ask.db, ask.user, made.id, contact)
    return _done(
        ask,
        made.id,
        fait=f"Client créé : {made.name}.",
        contact=args.contact_name,
        source=FILLED if found is not None else None if siret else _WITHOUT + source,
        a_verifier=to_check(ask, {"email": args.email, "phone": args.phone}),
    )


# ---------- a client completed ---------------------------------------------------------------


def _contact(ask: Asker, client: CrmClient, args: arg.ClientChange) -> ContactIn | None:
    if args.contact_name is None:
        return None
    known = _contact_named(ask, client, args.contact_name)
    return ContactIn(
        name=known.name if known is not None else args.contact_name,
        role=args.contact_role or (known.role if known is not None else None),
        phone=args.contact_phone or (known.phone if known is not None else None),
        email=args.contact_email or (known.email if known is not None else None),
    )


def _contact_named(ask: Asker, client: CrmClient, name: str) -> CrmContact | None:
    of_client = ask.db.scalars(select(CrmContact).where(CrmContact.client_id == client.id))
    found = [c for c in of_client if matches(name, [c.name])]
    return found[0] if len(found) == 1 else None


def edit_client(ask: Asker, args: arg.ClientChange) -> ToolOut:
    picked = pick(ask, args.what, ["client"])
    if picked.one is None:
        return doubt(args.what, picked)
    client = svc.get_client(ask.db, picked.one.id)
    if args.archive:
        question = f"J'archive le client {client.name} ? Ses devis et contrats restent."
        waits = consent.first(ask, question, "archive", client.id)
        if waits is not None:
            return waits
        svc.archive_client(ask.db, ask.user, client.id)
        return _done(ask, client.id, fait=f"{client.name} est archivé.")
    changed = args.model_dump(
        include={"name", "kind", "siret", "phone", "email", "postal_code", "city"},
        exclude_none=True,
    ) | ({"address_line": args.address} if args.address else {})
    if not (changed or args.contact_name or args.note):
        return ask_for("Que faut-il changer ou ajouter sur sa fiche ?", client=client.name)
    try:
        data = ClientIn(**{f: getattr(client, f) for f in ClientIn.model_fields} | changed)
        contact = _contact(ask, client, args)
    except ValidationError as exc:
        return misspelled(exc)
    if changed:
        svc.update_client(ask.db, ask.user, client.id, data)
    if contact is not None:
        known = _contact_named(ask, client, contact.name)
        if known is None:
            svc.add_contact(ask.db, ask.user, client.id, contact)
        else:
            svc.update_contact(ask.db, known.id, contact)
    if args.note:
        svc.add_note(ask.db, ask.user, client.id, NoteIn(body=args.note))
    given = {"email": args.email, "phone": args.phone, "contact_email": args.contact_email}
    return _done(
        ask,
        client.id,
        fait=f"C'est écrit sur la fiche de {client.name}.",
        contact=contact.model_dump(exclude_none=True) if contact is not None else None,
        note=args.note,
        a_verifier=to_check(ask, given),
    )
