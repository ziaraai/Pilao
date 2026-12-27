"""« Demandes » (ADR-095) by the assistant: what a client asks for, and the company's answer. The
quote is the one Pilao prepared with the company's own prices, changed by what the person says;
it leaves only on their « oui »."""

from typing import Annotated, Any, Literal

from pydantic import Field, StringConstraints, ValidationError

from app.domain.assistant import euros, long_day
from app.domain.crm_billing import round_cents
from app.schemas.assistant import ToolOut
from app.schemas.quotes import AddedLineIn
from app.schemas.request_offers import (
    CompanyRequestOut,
    OfferIn,
    PreparedLineOut,
    RequestItemOut,
    RequestSettingsIn,
)
from app.services.assistant import consent
from app.services.assistant.arguments import Arguments, Day, Figure, Maybe, Words, Yes
from app.services.assistant.asker import Asker
from app.services.assistant.clients import misspelled
from app.services.assistant.facts import quantity, said, unit_price
from app.services.assistant.records import ask_for, choose, refused
from app.services.requests import offers

SCREEN = "/crm/demandes"
_STATES = {
    "invited": "à répondre",
    "sending": "devis en cours d'envoi",
    "sent": "devis envoyé",
    "won": "gagnée",
    "lost": "perdue",
    "declined": "refusée",
    "expired": "trop tard",
}


class OfferLine(Arguments):
    service: Words = Field(description="Des mots de la ligne du devis préparé.")
    quantity: Figure | None = Field(default=None, gt=0, le=10**6)
    price_euros: Figure | None = Field(
        default=None, ge=0, le=10**6, description="HT, s'il est dit."
    )
    remove: Yes = False


class ClientRequests(Arguments):
    step: Literal["list", "read", "send", "decline", "settings"] = Field(
        description="list : celles reçues ; read : une demande et le devis préparé ; send : "
        "envoyer ce devis ; decline : ne pas répondre ; settings : la distance, la pause."
    )
    what: Words | None = Field(default=None, description="Des mots de la demande, ou sa ville.")
    day: Day | None = Field(default=None, description="send : quand l'entreprise peut commencer.")
    message: Annotated[str, StringConstraints(strip_whitespace=True, max_length=1000)] | None = (
        Field(default=None, description="send : un mot au client, s'il est dicté.")
    )
    lines: list[OfferLine] = Field(
        default_factory=list, max_length=50, description="send : ce qui change au devis préparé."
    )
    radius_km: int | None = Field(default=None, ge=1, le=300)
    paused: Maybe = Field(default=None, description="settings : true, ne plus en recevoir.")


def _row(item: RequestItemOut) -> dict[str, Any]:
    return said(
        objet=item.title,
        ville=item.city,
        distance=f"{item.km:.0f} km" if item.km is not None else None,
        etat=_STATES.get(item.status, item.status),
        repondre_avant=long_day(item.answer_by.date()) if item.status == "invited" else None,
        montant_ht=euros(item.total_ht_cents) if item.total_ht_cents is not None else None,
    )


def _line(line: PreparedLineOut) -> dict[str, Any]:
    known = line.price_cents is not None
    return said(
        prestation=line.label,
        quantite=f"{quantity(line.quantity)} {line.unit}",
        prix=unit_price(line.price_cents or 0, line.unit) if known else "à donner",
        d_apres=line.source,
        a_verifier="oui" if line.to_check else None,
    )


def _read(ask: Asker, shown: CompanyRequestOut) -> ToolOut:
    facts = _row(shown) | said(
        client=shown.client_name,
        demande=shown.text,
        pourquoi_vous=shown.reasons or None,
        devis_prepare=[_line(x) for x in shown.lines] or "se prépare",
        devis=shown.quote_number,
        probleme_du_devis=shown.quote_error,
    )
    return ToolOut(ok=True, facts=facts, open=f"{SCREEN}/{shown.id}")


def _settings(ask: Asker, args: ClientRequests) -> ToolOut:
    now = offers.settings_out(ask.db, ask.org)
    changed = args.radius_km is not None or args.paused is not None
    if changed:
        data = RequestSettingsIn(
            radius_km=now.radius_km if args.radius_km is None else args.radius_km,
            paused=now.paused if args.paused is None else args.paused,
        )
        now = offers.save_settings(ask.db, ask.org, data)
    facts = said(
        fait="Réglage des demandes enregistré." if changed else None,
        distance=f"{now.radius_km} km autour de {now.town or 'votre ville'}",
        en_pause="oui, aucune nouvelle demande" if now.paused else "non",
        metiers=now.trades,
    )
    return ToolOut(ok=True, facts=facts, open=SCREEN)


def _lines(
    ask: Asker, shown: CompanyRequestOut, args: ClientRequests
) -> list[AddedLineIn] | ToolOut:
    """The prepared quote with the changes said; every price is known or asked."""
    lines = {n: x for n, x in enumerate(shown.lines)}
    prices = {n: x.price_cents for n, x in lines.items()}
    counts = {n: x.quantity for n, x in lines.items()}
    for change in args.lines:
        at = choose(
            list(lines), change.service, lambda n: shown.lines[n].label, "Quelle ligne du devis ?"
        )
        if isinstance(at, ToolOut):
            return at
        if change.remove:
            del lines[at]
            continue
        if change.price_euros is not None:  # one nobody said is asked, never kept in silence
            known = ask.told(change.price_euros) is not None
            prices[at] = round_cents(change.price_euros * 100) if known else None
        if change.quantity is not None:
            counts[at] = str(change.quantity)
    asked = [f"« {x.label} » : quel prix HT ?" for n, x in lines.items() if prices[n] is None]
    if asked or not lines:
        return ask_for(asked or "Que faut-il mettre dans ce devis ?")
    return [
        AddedLineIn(label=x.label, unit=x.unit, quantity=counts[n], price_cents=prices[n] or 0)
        for n, x in lines.items()
    ]


def _send(ask: Asker, shown: CompanyRequestOut, args: ClientRequests) -> ToolOut:
    if shown.status != "invited":
        return refused(f"Cette demande a déjà une réponse : {_STATES.get(shown.status)}.")
    if not shown.prepared:
        return refused("Le devis se prépare encore : réessayez dans une minute.")
    lines = _lines(ask, shown, args)
    if isinstance(lines, ToolOut):
        return lines
    if args.day is None or args.day < ask.today:
        return ask_for("Quand pouvez-vous commencer ?")
    try:
        data = OfferIn(lines=lines, starts_on=args.day, message=args.message or "")
    except ValidationError as exc:
        return misspelled(exc)
    total = sum(round_cents(x.quantity * x.price_cents) for x in lines)
    question = (
        f"J'envoie le devis de {euros(total)} HT pour « {shown.title} », début le "
        f"{long_day(args.day)} ?"
    )
    waits = consent.first(ask, question, "offer", shown.id, total, args.day, args.message)
    if waits is not None:
        return waits
    now = offers.send(ask.db, ask.user, shown.id, data, ask.queue)
    text = f"Devis {now.quote_number} validé : il part au client dès que son PDF est prêt."
    return ToolOut(ok=True, facts={"fait": text}, open=f"{SCREEN}/{shown.id}")


def client_requests(ask: Asker, args: ClientRequests) -> ToolOut:
    if args.step == "settings":
        return _settings(ask, args)
    every = offers.all_of(ask.db).items
    if args.step == "list":
        rows = [_row(x) for x in every[:20]]
        waiting = sum(x.status == "invited" for x in every)
        facts = {"nombre": len(every), "a_repondre": waiting, "demandes": rows}
        return ToolOut(ok=True, facts=facts, open=SCREEN)
    item = choose(every, args.what, lambda x: f"{x.title}, {x.city or ''}", "Quelle demande ?")
    if isinstance(item, ToolOut):
        return item
    shown = offers.one(ask.db, item.id)
    if args.step == "read":
        return _read(ask, shown)
    if args.step == "send":
        return _send(ask, shown, args)
    waits = consent.first(ask, f"Je refuse la demande « {shown.title} » ?", "decline", shown.id)
    if waits is not None:
        return waits
    offers.decline(ask.db, ask.user, shown.id, ask.queue)
    text = "Demande refusée : elle est proposée à une autre entreprise."
    return ToolOut(ok=True, facts={"fait": text}, open=SCREEN)
