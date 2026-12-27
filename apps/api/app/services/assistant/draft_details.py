"""What a quote or an invoice says besides its lines (ADR-097): its number, the deposit asked, the
address of the work, the notes, what a public buyer wants written on its invoice."""

import json
from dataclasses import replace
from typing import Any, Literal

from pydantic import Field, ValidationError

from app.core.errors import ApiError
from app.schemas.assistant import ToolOut
from app.services import credits, crm_clients, crm_invoices
from app.services.assistant import consent
from app.services.assistant.arguments import WHAT, Arguments, Figure, Maybe, Text, Words
from app.services.assistant.asker import Asker
from app.services.assistant.clients import misspelled
from app.services.assistant.facts import quantity
from app.services.assistant.line_changes import OLD_VERSION, read_draft, shown, write_draft
from app.services.assistant.records import ask_for, card, choose, doubt, pick, refused
from app.services.crm_clients import STAGE_NAMES


class DraftDetails(Arguments):
    what: Words = Field(description="Le devis ou la facture. " + WHAT)
    kind: Literal["quote", "invoice"] | None = None
    address: Words | None = Field(
        default=None, description="L'adresse d'intervention, une de celles du client."
    )
    number: Words | None = Field(default=None, description="Devis : son numéro.")
    deposit_percent: Figure | None = Field(
        default=None, ge=0, le=100, description="Devis : l'acompte demandé, en %."
    )
    note: Text | None = Field(default=None, description="Facture : la note du bas.")
    engagement_number: Words | None = Field(
        default=None, description="Facture d'un client public : le numéro d'engagement."
    )
    service_code: Words | None = Field(default=None, description="Son code service (Chorus Pro).")
    reverse_charge: Maybe = Field(
        default=None, description="Facture : autoliquidation de la TVA (sous-traitance du BTP)."
    )


_OF_QUOTE = {"number", "deposit_bp"}
_OF_INVOICE = {"note", "engagement_number", "service_code", "reverse_charge"}


def _given(args: DraftDetails) -> dict[str, Any]:
    deposit = args.deposit_percent
    values = {
        "number": args.number,
        "deposit_bp": None if deposit is None else round(deposit * 100),
        "note": args.note,
        "engagement_number": args.engagement_number,
        "service_code": args.service_code,
        "reverse_charge": args.reverse_charge,
    }
    return {k: v for k, v in values.items() if v is not None}


def _told(args: DraftDetails) -> list[str]:
    """What changes, for the question and for the answer."""
    deposit = args.deposit_percent
    words = [
        ("numéro", args.number),
        ("acompte de", None if deposit is None else f"{quantity(deposit)} %"),
        ("note", args.note and f"« {args.note} »"),
        ("numéro d'engagement", args.engagement_number),
        ("code service", args.service_code),
        (
            "autoliquidation :",
            args.reverse_charge is not None and ("oui" if args.reverse_charge else "non"),
        ),
    ]
    return [f"{name} {value}" for name, value in words if value]


def draft_details(ask: Asker, args: DraftDetails) -> ToolOut:
    picked = pick(ask, args.what, [args.kind] if args.kind else ["quote", "invoice"])
    if picked.one is None:
        return doubt(args.what, picked)
    item = picked.one
    credits.lock_org(ask.db, ask.org.id)  # one change at a time: each sees the one before
    draft = read_draft(ask, item)
    if draft.kind == "invoice" and draft.stage != "draft":
        raise ApiError(409, "invoice_issued", crm_invoices.ISSUED)
    deposit = args.deposit_percent
    if deposit and ask.told(deposit) is None:
        return ask_for("Un acompte de combien de % ?")
    given = _given(args)
    if given.keys() & (_OF_INVOICE if draft.kind == "quote" else _OF_QUOTE):
        only = "une facture" if draft.kind == "quote" else "un devis"
        return refused(f"Cela n'existe que sur {only}.")
    told = _told(args)
    if args.address:
        if draft.bid_id is not None:
            return refused("L'adresse de ce devis est celle de son dossier : elle se change là.")
        client = crm_clients.get_client(ask.db, draft.fields["client_id"])
        sites = crm_clients.client_out(ask.db, client).sites
        site = choose(sites, args.address, lambda s: s.name, "Quelle adresse du client ?")
        if isinstance(site, ToolOut):
            return site
        given["site_id"] = site.id
        told.append(f"adresse « {site.name} »")
    if not given:
        return ask_for("Que faut-il changer sur ce document ?")
    if draft.kind == "quote" and draft.stage != "draft":  # its client has it
        name = STAGE_NAMES[draft.stage].lower()
        order = json.dumps(given, sort_keys=True, default=str)
        question = f"« {item.title} » est déjà {name} : je le modifie ({', '.join(told)}) ?"
        waits = consent.first(ask, question, "details", item.id, order)
        if waits is not None:
            return waits.model_copy(update={"cards": [card(item)]})
    try:
        write_draft(ask, replace(draft, fields=draft.fields | given))
    except ValidationError as exc:
        return misspelled(exc)
    late = {"a_savoir": OLD_VERSION} if draft.stage in ("sent", "accepted") else {}
    return shown(ask, item, fait=f"C'est écrit sur le document : {', '.join(told)}.", **late)
