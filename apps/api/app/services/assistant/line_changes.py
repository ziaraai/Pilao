"""A quote or an invoice in draft, changed by what the person says (ADR-083): its lines, one
discount, the total they want, its VAT, its client. All of it or nothing: a doubt on one line is
asked and nothing is written. Pilao counts; a price comes from the person or from « Ma liste de
prix ». What was there before is kept in the company's journal, to undo it."""

import json
import uuid
from collections.abc import Sequence
from dataclasses import dataclass, field, replace
from decimal import Decimal
from typing import Any

from pydantic import ValidationError
from sqlalchemy import select

from app.core.errors import ApiError
from app.db.models import AssistantEntry, AuditLog, Bid
from app.domain import draft_lines as dl
from app.domain.assistant import euros, percent, unit_of
from app.domain.crm import normalize_name
from app.domain.crm_billing import VAT_RATES, round_cents
from app.schemas.assistant import ToolOut
from app.schemas.crm import CrmQuoteIn
from app.schemas.crm_billing import InvoiceIn
from app.schemas.crm_search import SearchItemOut, SearchKind
from app.schemas.pricing import ServiceOut
from app.schemas.quotes import QuoteSettingsIn
from app.services import credits, crm_invoices, crm_quotes, pricing, quotes
from app.services.assistant import consent
from app.services.assistant.arguments import DraftChange, LineChange, QuoteLine
from app.services.assistant.asker import Asker
from app.services.assistant.drafts import priced_line
from app.services.assistant.facts import invoice_facts, line_said, quote_facts
from app.services.assistant.records import again, card, doubt, one_of, pick
from app.services.crm_clients import STAGE_NAMES

TOOL = "change_lines"
ACTION = "assistant_lines"  # in the company's journal: what was there before, and after
UNDONE = "assistant_lines_undone"
_NO_VAT = ("sans tva", "pas de tva", "exoner", "autoliquid", "franchise")
SHOWN = 8  # lines named in a question or an answer
FROM_FILE = "Cette ligne vient du fichier de prix de l'acheteur : elle se change à l'étape Prix."
ONLY_LINE = "Il ne resterait aucune ligne : faut-il supprimer ce brouillon ?"
NOTHING = "Que faut-il changer : une ligne, un prix, une remise, l'objet ?"
RATES = "Quel taux de TVA : 20, 10, 5,5, 2,1 ou 0 % ?"
NOT_UNDONE = (
    "Il n'y a rien à annuler : il a été changé à l'écran depuis, ou jamais par l'assistant."
)
OF_DOSSIER = "L'objet et le client de ce devis sont ceux de sa consultation : ils se changent là."
OF_QUOTE = "La durée de validité et le prix global n'existent que sur un devis."
OLD_VERSION = "Le client a encore l'ancienne version : celle-ci est à lui renvoyer."


class _Ask(Exception):
    """Something to ask the person: nothing is written."""

    key = "a_demander"


class _No(_Ask):
    """What cannot be done here, and where it is."""

    key = "probleme"


@dataclass(frozen=True)
class _Draft:
    """A quote or an invoice, as what can be written again."""

    kind: SearchKind
    id: uuid.UUID
    stage: str
    fields: dict[str, Any]  # as the screen sends them, the lines apart
    lines: list[dict[str, Any]]
    file_lines: list[dict[str, Any]] = field(default_factory=list)  # of the buyer's price file
    bid_id: uuid.UUID | None = None

    @property
    def vat_bp(self) -> int:
        """The rate of the document: the quote's, else that of the invoice's largest lines."""
        if self.kind == "quote":
            return int(self.fields["vat_bp"])
        bases: dict[int, int] = {}
        for x in self.lines:
            bases[x["vat_bp"]] = bases.get(x["vat_bp"], 0) + abs(dl.amount(x))
        return max(bases, key=lambda rate: bases[rate], default=2000)

    @property
    def rates(self) -> set[int]:
        return {self.vat_bp} if self.kind == "quote" else {x["vat_bp"] for x in self.lines}

    def kept(self) -> dict[str, Any]:
        """What is written in the journal, to come back to it."""
        kept = {k: v if v is None or isinstance(v, int) else str(v) for k, v in self.fields.items()}
        return {"lines": self.lines, "fields": kept}


# ---------- reading and writing ------------------------------------------------------------


def _quote(ask: Asker, quote_id: uuid.UUID) -> _Draft:
    quote = crm_quotes.get_quote(ask.db, quote_id)
    names = ["vat_bp", "validity_days", "global_price"]
    names += ["title", "client_id", "site_id"] if quote.bid_id is None else []
    from_file = []
    if quote.bid_id is not None:
        table = quotes.table_of(ask.db, quote, ask.db.get_one(Bid, quote.bid_id))
        rows = (table.rows if table else [])[: -len(_counted(quote.added_lines)) or None]
        from_file = [
            {"label": r.label, "unit": r.unit, "quantity": "1", "price_cents": r.total_cents}
            for r in rows
            if r.total_cents is not None
        ]
    return _Draft(
        "quote",
        quote.id,
        quote.stage,
        {name: getattr(quote, name) for name in names},
        [dict(x) for x in quote.added_lines],
        from_file,
        quote.bid_id,
    )


def _counted(lines: Sequence[dict[str, Any]]) -> list[dict[str, Any]]:
    return [x for x in lines if not x.get("option")]


def _invoice(ask: Asker, invoice_id: uuid.UUID) -> _Draft:
    invoice = crm_invoices.get_invoice(ask.db, invoice_id)
    names = [name for name in InvoiceIn.model_fields if name != "lines"]
    return _Draft(
        "invoice",
        invoice.id,
        invoice.status,
        {name: getattr(invoice, name) for name in names},
        [dict(x) for x in invoice.lines],
    )


def _read(ask: Asker, item: SearchItemOut) -> _Draft:
    return _quote(ask, item.id) if item.kind == "quote" else _invoice(ask, item.id)


def _write(ask: Asker, now: _Draft) -> None:
    """Through the services of the screens, with their checks."""
    if now.kind == "invoice":
        invoice = InvoiceIn.model_validate({**now.fields, "lines": now.lines})
        crm_invoices.update_invoice(ask.db, ask.user, now.id, invoice)
        return
    if now.bid_id is not None:
        settings = QuoteSettingsIn.model_validate({**now.fields, "added_lines": now.lines})
        bid = ask.db.get_one(Bid, now.bid_id)
        quotes.update_quote(ask.db, ask.user, bid, settings, ask.queue)
        return
    quote = CrmQuoteIn.model_validate({**now.fields, "lines": now.lines})
    crm_quotes.update_quote(ask.db, ask.user, now.id, quote, ask.queue, making=True)


# ---------- the lines ----------------------------------------------------------------------


def _said(line: dl.Line) -> str:
    price, option = int(line["price_cents"]), bool(line.get("option"))
    return line_said(line["label"], line["quantity"], line["unit"], price, option)


def _values(line: dl.Line) -> str:
    """« 120 m² à 2,50 € », without its name."""
    return _said({**line, "label": ""}).removeprefix(" : ")


def _which(ask: Asker, change: LineChange, draft: _Draft, lines: list[dict[str, Any]]) -> list[int]:
    """The places of the line named, among these: one, or all when all are named."""
    if change.line is None:
        plain = [n for n, x in enumerate(lines) if not dl.is_discount(x)]
        if len(plain) == 1 and not draft.file_lines:
            return plain
        raise _Ask(f"Quelle ligne ? {_names(lines)}")
    found = dl.named(change.line, lines)
    if not found:
        if dl.named(change.line, draft.file_lines):
            raise _No(FROM_FILE)
        raise _Ask(f"Il n'y a aucune ligne « {change.line} » : laquelle ? {_names(lines)}")
    if len(found) == 1 or dl.every(change.line) or all(dl.is_discount(lines[n]) for n in found):
        return found
    raise _Ask(f"« {change.line} » : laquelle ? {_names([lines[n] for n in found])}")


def _names(lines: Sequence[dl.Line]) -> str:
    more = f", et {len(lines) - SHOWN} autres" if len(lines) > SHOWN else ""
    return ", ".join(f"« {x['label']} »" for x in lines[:SHOWN]) + more


def _new_line(
    ask: Asker, change: LineChange, draft: _Draft, services: Sequence[ServiceOut]
) -> dict[str, Any]:
    if change.service is None:
        raise _Ask("Quelle prestation faut-il ajouter, avec sa quantité ?")
    said = QuoteLine(
        service=change.service,
        quantity=change.quantity,
        unit=change.unit,
        price_euros=change.price_euros,
    )
    line, question = priced_line(ask, said, services)
    if line is None:
        raise _Ask(question or NOTHING)
    if draft.kind == "quote":
        return line.model_copy(update={"option": bool(change.option)}).stored()
    made = line.stored()
    kept = {k: made[k] for k in ("label", "unit", "quantity", "price_cents")}
    return kept | {"vat_bp": draft.vat_bp, "origin": "free", "flag": None}


def _new_price(
    ask: Asker, change: LineChange, line: dict[str, Any], services: Sequence[ServiceOut]
) -> int:
    """Its price now: dictated, higher or lower by a rate, that of the list for another unit."""
    price, label = int(line["price_cents"]), line["label"]
    if change.price_euros is not None:
        if ask.told(change.price_euros) is None:
            raise _Ask(f"Quel prix HT pour « {label} » ?")
        dictated = round_cents(change.price_euros * 100)
        return -dictated if price < 0 else dictated  # what an advance takes off stays so
    if change.percent is not None:
        if ask.told(abs(change.percent)) is None:
            raise _Ask(f"De combien de % faut-il changer le prix de « {label} » ?")
        return dl.raised(price, change.percent)
    unit = unit_of(change.unit)
    if unit is not None and unit != line["unit"]:
        name = normalize_name(change.service or label)
        same = [s for s in services if normalize_name(s.name) == name and s.unit == unit]
        if len(same) != 1 or not same[0].price_cents:
            raise _Ask(f"Quel prix HT par {unit} pour « {label} » ?")
        return same[0].price_cents
    return price


def _changed_line(
    ask: Asker, change: LineChange, line: dict[str, Any], services: Sequence[ServiceOut]
) -> dict[str, Any]:
    unit = unit_of(change.unit)
    if change.unit is not None and unit is None:
        raise _Ask(
            f"« {line['label']} » : dans quelle unité (heure, m², forfait, jour, passage…) ?"
        )
    now = {**line, "price_cents": _new_price(ask, change, line, services)}
    if unit is not None and unit != line["unit"]:
        now["unit"] = unit
        now.pop("cost_cents", None)  # it was the cost of another unit
    if change.service is not None:
        now["label"] = change.service
    if change.quantity is not None:
        now["quantity"] = format(change.quantity.normalize(), "f")
    if change.option is not None and "vat_bp" not in line:
        now["option"] = change.option
    if now == line:
        raise _Ask(f"Que faut-il changer sur « {line['label']} » ?")
    return now


def _apply(
    ask: Asker, draft: _Draft, args: DraftChange
) -> tuple[list[dict[str, Any]], list[str], DraftChange]:
    """The lines after each change, in the order they were said, and what is told of it. A
    discount named as a line is the discount of the document."""
    services = pricing.services_out(ask.db, ask.org.id)
    lines, told = [dict(x) for x in draft.lines], []
    for change in args.changes:
        if change.do == "add":
            made = _new_line(ask, change, draft, services)
            at = next(iter(dl.discounts(lines)), len(lines))  # the discount stays the last
            lines.insert(at, made)
            told.append(f"Ajouté : {_said(made)}")
            continue
        places = _which(ask, change, draft, lines)
        if all(dl.is_discount(lines[n]) for n in places):
            args = _as_discount(change, args)
            continue
        if change.do == "remove":
            told += [f"Retiré : {lines[n]['label']}" for n in places]
            lines = [x for n, x in enumerate(lines) if n not in places]
            continue
        before = [lines[n] for n in places]
        for n in places:
            lines[n] = _changed_line(ask, change, lines[n], services)
        told += _told(change, before, [lines[n] for n in places])
    return lines, told, args


def _as_discount(change: LineChange, args: DraftChange) -> DraftChange:
    if change.do == "remove":
        return args.model_copy(update={"discount_percent": Decimal(0)})
    if change.percent is not None:
        return args.model_copy(update={"discount_percent": abs(change.percent)})
    if change.price_euros is not None:
        return args.model_copy(update={"discount_euros": change.price_euros})
    raise _Ask("Quelle remise : en % ou en euros ?")


def _told(
    change: LineChange, before: list[dict[str, Any]], after: list[dict[str, Any]]
) -> list[str]:
    if len(before) > 1 and change.percent is not None:
        way = "montés" if change.percent > 0 else "baissés"
        return [f"{len(before)} prix {way} de {_rate(abs(change.percent))}"]
    out = []
    for old, new in zip(before, after, strict=True):
        was = f"{old['label']}, {_values(old)}" if old["label"] != new["label"] else _values(old)
        out.append(f"{_said(new)} (avant : {was})")
    return out


def _rate(rate: Decimal) -> str:
    return percent(round_cents(rate * 100)) or ""


# ---------- the discount, the rest ---------------------------------------------------------


def _wanted(ask: Asker, draft: _Draft, args: DraftChange, amount: Decimal) -> int:
    """An amount the person gave, HT."""
    if ask.told(amount) is None:
        raise _Ask("Quel montant, en euros HT ?")
    cents = round_cents(amount * 100)
    if not args.with_vat:
        return cents
    if len(draft.rates) > 1:
        raise _Ask("Cette facture a plusieurs taux de TVA : quel montant HT ?")
    return dl.ht_of(cents, draft.vat_bp)


def _discounted(
    ask: Asker, draft: _Draft, args: DraftChange, lines: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    """The lines with the discount asked for, or with theirs counted again."""
    from_file = [x | {"from_file": True} for x in draft.file_lines]
    whole, before = from_file + lines, from_file + draft.lines
    try:
        if args.total_euros is not None:
            wanted = _wanted(ask, draft, args, args.total_euros)
            made = dl.discounted(whole, total=wanted)
        elif args.discount_euros:
            wanted = _wanted(ask, draft, args, args.discount_euros)
            made = dl.discounted(whole, cents=wanted)
        elif args.discount_euros is not None and not args.discount_percent:
            made = dl.discounted(whole, cents=0)
        elif args.discount_percent is not None:
            if args.discount_percent and ask.told(args.discount_percent) is None:
                raise _Ask("Une remise de combien de % ?")
            made = dl.discounted(whole, percent=args.discount_percent)
        else:
            made = dl.followed(before, whole)
    except dl.TooHigh:
        full = euros(dl.total([x for x in whole if not dl.is_discount(x)]))
        raise _Ask(
            f"Sans remise, le total est de {full} HT : quel prix faut-il changer ?"
            if args.total_euros is not None
            else f"La remise dépasse le montant, {full} HT : quelle remise ?"
        ) from None
    return [x for x in made if not x.get("from_file")]


def _discount_told(before: list[dict[str, Any]], after: list[dict[str, Any]]) -> list[str]:
    old = [before[n] for n in dl.discounts(before)]
    new = [after[n] for n in dl.discounts(after)]
    if old == new:
        return []
    if not new:
        return ["Remise retirée"]
    return [f"{new[0]['label']} : {euros(sum(dl.amount(x) for x in new))}"]


def _vat_said(ask: Asker, rate: Decimal) -> bool:
    """A rate is the person's own; none at all is also said in words."""
    if ask.told(rate) is not None:
        return True
    said = normalize_name(" ".join(ask.said))
    return not rate and any(words in said for words in _NO_VAT)


def _rest(
    ask: Asker, draft: _Draft, args: DraftChange, lines: list[dict[str, Any]]
) -> tuple[_Draft, list[str]]:
    """The VAT, the object, the client, and what only a quote has."""
    fields, told = dict(draft.fields), []
    if args.vat_percent is not None:
        rate = round_cents(args.vat_percent * 100)
        if rate not in VAT_RATES or not _vat_said(ask, args.vat_percent):
            raise _Ask(RATES)
        if draft.kind == "quote":
            fields["vat_bp"] = rate
        else:
            lines = [{**x, "vat_bp": rate} for x in lines]
        told.append(f"TVA à {percent(rate)}")
    if draft.bid_id is not None and (args.title or args.client):
        raise _No(OF_DOSSIER)
    if draft.kind == "invoice" and (args.validity_days or args.global_price is not None):
        raise _No(OF_QUOTE)
    if args.title:
        fields["title"] = args.title
        told.append(f"Objet : {args.title}")
    if args.client:
        client = one_of(ask, args.client, ["client"])
        if isinstance(client, ToolOut):
            raise _Ask(f"« {args.client} » : quel client ? Aucun, ou plusieurs, ont ce nom.")
        if client.id != fields["client_id"]:
            fields |= {"client_id": client.id, "site_id": None}
        told.append(f"Client : {client.title}")
    if args.validity_days is not None:
        fields["validity_days"] = args.validity_days
        told.append(f"Valable {args.validity_days} jours")
    if args.global_price is not None:
        fields["global_price"] = args.global_price
        told.append(
            "Seul le prix global est montré" if args.global_price else "Le détail est montré"
        )
    return replace(draft, fields=fields, lines=lines), told


# ---------- undoing ------------------------------------------------------------------------


def _journal(ask: Asker, action: str, before: _Draft) -> None:
    """What was there and what is there now, for the company's journal and to undo it."""
    item_kind = "quote" if before.kind == "quote" else "crm_invoice"
    now = _quote(ask, before.id) if before.kind == "quote" else _invoice(ask, before.id)
    ask.db.add(
        AuditLog(
            org_id=ask.org.id,
            user_id=ask.user.id,
            action=action,
            entity=item_kind,
            entity_id=before.id,
            meta={"before": before.kept(), "after": now.kept()},
        )
    )
    ask.db.commit()


def _before(ask: Asker, draft: _Draft) -> _Draft | None:
    """What this document was before the assistant's last change still in place."""
    logs = ask.db.scalars(
        select(AuditLog)
        .where(AuditLog.entity_id == draft.id, AuditLog.action == ACTION)
        .order_by(AuditLog.at.desc(), AuditLog.id)
    )
    current = draft.kept()
    log = next((x for x in logs if x.meta["after"] == current), None)
    if log is None:
        return None
    kept = log.meta["before"]
    return replace(draft, fields=kept["fields"], lines=kept["lines"])


# ---------- the tool -----------------------------------------------------------------------


def _done_already(ask: Asker, args: DraftChange) -> AssistantEntry | None:
    """The same order given again by the model, the person having said nothing since."""
    if ask.talk is None:
        return None
    entries = ask.db.scalars(
        select(AssistantEntry)
        .where(AssistantEntry.conversation_id == ask.talk.id)
        .order_by(AssistantEntry.seq.desc())
        .limit(12)
    )
    for e in entries:
        if e.kind == "user":
            return None
        if e.tool == TOOL and e.ok and _same(e.args, args):
            return e
    return None


def _same(kept: dict[str, Any] | None, args: DraftChange) -> bool:
    try:
        return DraftChange.model_validate(kept or {}) == args
    except ValidationError:
        return False


def _shown(ask: Asker, item: SearchItemOut, **facts: Any) -> ToolOut:
    now = again(ask, item.kind, item.id) or item
    if item.kind == "quote":
        quote = crm_quotes.one_quote(ask.db, item.id)
        known, draft = quote_facts(quote), quote.stage == "draft"
    else:
        invoice = crm_invoices.one_invoice(ask.db, item.id)
        known, draft = invoice_facts(invoice), invoice.status == "draft"
    known.pop("il_manque_pour_l_emettre", None)  # said when it is issued
    return ToolOut(ok=True, facts=known | facts, open=now.href, cards=[card(now, draft)])


def _amounts(ask: Asker, item: SearchItemOut) -> str:
    out: Any = (
        crm_quotes.one_quote(ask.db, item.id)
        if item.kind == "quote"
        else crm_invoices.one_invoice(ask.db, item.id)
    )
    return f"{euros(out.total_ht_cents)} HT, {euros(out.total_ttc_cents)} TTC"


def _problem(exc: ValidationError) -> str:
    """A refusal of the screens' own checks, already worded for a person."""
    for error in exc.errors():
        if error["type"] == "value_error":
            return str(error["msg"]).removeprefix("Value error, ")
    return "Il y a trop de lignes, ou une valeur hors des limites."


def change_lines(ask: Asker, args: DraftChange) -> ToolOut:
    picked = pick(ask, args.what, [args.kind] if args.kind else ["quote", "invoice"])
    drafts = [i for i in picked.several if _read(ask, i).stage == "draft"]
    item = picked.one or (drafts[0] if len(drafts) == 1 else None)  # the only one to change
    if item is None:
        return doubt(args.what, picked)
    credits.lock_org(ask.db, ask.org.id)  # one change at a time: each sees the one before
    if _done_already(ask, args) is not None:
        return _shown(ask, item, fait="C'est déjà fait.")
    draft = _read(ask, item)
    if draft.kind == "invoice" and draft.stage != "draft":
        raise ApiError(409, "invoice_issued", crm_invoices.ISSUED)
    try:
        if args.undo:
            now, told = _before(ask, draft), ["Annulé"]
            if now is None:
                return ToolOut(ok=False, facts={"probleme": NOT_UNDONE}, cards=[card(item)])
        else:
            lines, told, asked = _apply(ask, draft, args)
            if not lines and not draft.file_lines:
                raise _Ask(ONLY_LINE)
            now, rest = _rest(ask, draft, asked, _discounted(ask, draft, asked, lines))
            told += _discount_told(draft.lines, now.lines) + rest
            if now == draft:
                raise _Ask(NOTHING)
        waits = _sent_already(ask, item, draft, now, args)
        if waits is not None:
            return waits
        _write(ask, now)
    except _Ask as exc:
        return ToolOut(ok=False, facts={exc.key: str(exc)}, cards=[card(item)])
    except ValidationError as exc:
        return ToolOut(ok=False, facts={"probleme": _problem(exc)}, cards=[card(item)])
    _journal(ask, UNDONE if args.undo else ACTION, draft)
    facts = {"fait": ". ".join([*told, f"Nouveau total : {_amounts(ask, item)}"]) + "."}
    if draft.kind == "quote" and draft.stage in ("sent", "accepted"):
        facts["a_savoir"] = OLD_VERSION
    return _shown(ask, item, **facts)


def _sent_already(
    ask: Asker, item: SearchItemOut, draft: _Draft, now: _Draft, args: DraftChange
) -> ToolOut | None:
    """A quote the client has: only after a « oui », with its new amount."""
    if draft.kind == "invoice" or draft.stage == "draft":
        return None
    ht = dl.total([*now.file_lines, *now.lines])
    question = (
        f"« {item.title} » est déjà {STAGE_NAMES[draft.stage].lower()} : je le modifie quand même "
        f"(nouveau total : {euros(ht)} HT) ?"
    )
    order = json.dumps(args.model_dump(mode="json", exclude={"what"}), sort_keys=True)
    waits = consent.first(ask, question, "lines", item.id, order)
    return waits.model_copy(update={"cards": [card(item)]}) if waits is not None else None
