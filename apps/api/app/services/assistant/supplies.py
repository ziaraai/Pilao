"""The suppliers and the orders the person dictates (ADR-097). A supplier is written after their
« oui »; an order is written as a draft, shown on the screen, and Pilao asks whether to place it.
A price is the article's or the person's: never one of the model's."""

import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any

from pydantic import ValidationError
from sqlalchemy import select

from app.core.errors import ApiError
from app.db.models import CrmOrder, CrmSupplier
from app.domain.assistant import euros, long_day, ref_of, said_words, unit_of
from app.domain.crm import matches, normalize_name
from app.domain.crm_billing import round_cents
from app.domain.page_search import stems
from app.schemas.assistant import ToolOut
from app.schemas.crm_execution import ProductOut
from app.schemas.crm_logistics import OrderIn, OrderLineIn, OrderOut, SupplierIn
from app.schemas.crm_search import SearchItemOut
from app.services import crm_orders, crm_suppliers, crm_team
from app.services.assistant import arguments as arg
from app.services.assistant import consent, crm_acts
from app.services.assistant.asker import Asker
from app.services.assistant.clients import misspelled, to_check
from app.services.assistant.drafts import mark
from app.services.assistant.facts import quantity, said, supplier_facts
from app.services.assistant.records import Picked, ask_for, card, doubt, one_of, pick

SCREEN = "/crm/commandes?onglet=fournisseurs"
_TWICE = timedelta(minutes=15)  # the same order said again: heard twice, or repeated


# ---------- a supplier ---------------------------------------------------------------------


def _card_of(ask: Asker, supplier_id: uuid.UUID) -> SearchItemOut | None:
    return pick(ask, ref_of(supplier_id), ["supplier"]).one


def _shown(ask: Asker, supplier: CrmSupplier, **more: Any) -> ToolOut:
    item = _card_of(ask, supplier.id)
    facts = supplier_facts(crm_suppliers.one_supplier(ask.db, supplier))
    return ToolOut(
        ok=True,
        facts=said(**more) | facts,
        open=item.href if item else SCREEN,
        cards=[card(item)] if item else [],
    )


def _of_name(ask: Asker, name: str) -> CrmSupplier | None:
    live = ask.db.scalars(select(CrmSupplier).where(CrmSupplier.archived_at.is_(None)))
    return next((s for s in live if normalize_name(s.name) == normalize_name(name)), None)


def _given(args: arg.SupplierChange) -> dict[str, Any]:
    fields = {"contact_name", "phone", "email", "delay_days", "note"}
    return args.model_dump(include=fields, exclude_none=True)


def _create(ask: Asker, args: arg.SupplierChange) -> ToolOut:
    known = _of_name(ask, args.what)
    if known is not None:
        return _shown(ask, known, deja_la="Ce fournisseur existe déjà : sa fiche est ouverte.")
    given = _given(args)
    try:
        data = SupplierIn(name=args.what, **given)
    except ValidationError as exc:
        return misspelled(exc)
    told = [args.contact_name, args.phone, data.email]
    told += [f"livré en {args.delay_days} jours"] if args.delay_days is not None else []
    told += [args.note]
    detail = ", ".join(t for t in told if t)
    near = pick(ask, args.what, ["supplier"])
    alike = near.one or next(iter([*near.several, *near.near]), None)
    question = f"Je crée le fournisseur {data.name}" + (f" ({detail})" if detail else "") + " ?"
    if alike is not None:
        question = f"Vous avez déjà le fournisseur {alike.title}. {question}"
    waits = consent.first(ask, question, "supplier", normalize_name(data.name), detail)
    if waits is not None:
        return waits
    made = crm_suppliers.create_supplier(ask.db, ask.user, data)
    return _shown(
        ask,
        crm_suppliers.get_supplier(ask.db, made.id),
        fait=f"Fournisseur créé : {made.name}.",
        a_verifier=to_check(ask, {"email": data.email, "phone": args.phone}),
    )


def change_supplier(ask: Asker, args: arg.SupplierChange) -> ToolOut:
    if args.step == "create":
        return _create(ask, args)
    item = one_of(ask, args.what, ["supplier"])
    if isinstance(item, ToolOut):
        return item
    supplier = crm_suppliers.get_supplier(ask.db, item.id)
    if args.step == "archive":
        question = f"J'archive le fournisseur {supplier.name}, en gardant ses commandes ?"
        waits = consent.first(ask, question, "archive", supplier.id)
        if waits is not None:
            return waits.model_copy(update={"cards": [card(item)]})
        crm_suppliers.archive_supplier(ask.db, ask.user, supplier.id)
        text = f"{supplier.name} est archivé."
        return ToolOut(ok=True, facts={"fait": text}, open=SCREEN)
    changed = _given(args) | ({"name": args.name} if args.name else {})
    if not changed:
        return crm_acts.asks("Que faut-il changer sur sa fiche ?", item)
    try:
        kept = {f: getattr(supplier, f) for f in SupplierIn.model_fields}
        data = SupplierIn(**kept | changed)
    except ValidationError as exc:
        return misspelled(exc)
    crm_suppliers.update_supplier(ask.db, ask.user, supplier.id, data)
    return _shown(
        ask,
        supplier,
        fait=f"C'est écrit sur la fiche de {data.name}.",
        a_verifier=to_check(ask, {"email": args.email, "phone": args.phone}),
    )


# ---------- the articles named --------------------------------------------------------------


@dataclass(frozen=True)
class _Line:
    data: OrderLineIn | None = None  # ready
    question: str | None = None
    article: ProductOut | None = None


def _articles(ask: Asker, words: str, supplier: uuid.UUID | None) -> list[ProductOut]:
    """The articles of the stock the words name: the exact name, else each one that holds them
    all (« sacs poubelle »), the supplier's own first."""
    stock = crm_team.list_products(ask.db)
    exact = [p for p in stock if normalize_name(p.name) == normalize_name(words)]
    wanted = " ".join(stems(said_words(words) or words))
    found = exact or [p for p in stock if wanted and matches(wanted, [p.name, p.supplier_ref])]
    return [p for p in found if supplier and p.supplier_id == supplier] or found


def _same_unit(a: str, b: str) -> bool:
    first, second = (unit_of(u) or normalize_name(u).rstrip("sx") for u in (a, b))
    return first == second


def _price(ask: Asker, item: arg.OrderItem, known: int | None) -> int | None:
    """In cents: the person's own, else the article's; 0 only when nobody knows it."""
    if item.price_euros and ask.told(item.price_euros) is not None:
        return round_cents(item.price_euros * 100)
    return known or (0 if item.price_euros == 0 else None)


def _new_line(ask: Asker, item: arg.OrderItem, supplier: uuid.UUID | None) -> _Line:
    """A line of the order, or the question to ask about it."""
    found = _articles(ask, item.article, supplier)
    if len(found) > 1:
        names = " ou ".join(p.name for p in found[:5])
        return _Line(question=f"« {item.article} » : {names} ?")
    article = found[0] if found else None
    name = article.name if article else item.article
    unit = article.unit if article else (item.unit or "u")
    if article and item.unit and not _same_unit(item.unit, article.unit):
        text = f"« {name} » se compte en {article.unit} : combien ?"
        return _Line(question=text, article=article)
    price = _price(ask, item, article.cost_cents if article else None)
    if item.quantity is None:
        return _Line(question=f"« {name} » : combien ?", article=article)
    if price is None:
        text = f"« {name} » : quel prix HT par {unit}, si vous le connaissez ?"
        return _Line(question=text.replace(" par u,", " l'unité,"), article=article)
    data = OrderLineIn(
        product_id=article.id if article else None,
        label=name,
        supplier_ref=article.supplier_ref if article else None,
        unit=unit,
        quantity=item.quantity.quantize(Decimal("0.01")),
        unit_cost_cents=price,
    )
    return _Line(data=data, article=article)


# ---------- the order ----------------------------------------------------------------------


def _where(ask: Asker, args: arg.NewOrder) -> dict[str, Any] | ToolOut:
    """What is said of the delivery: the work, the day, the note."""
    out: dict[str, Any] = {}
    if args.project is not None:
        work = one_of(ask, args.project, ["project"])
        if isinstance(work, ToolOut):
            return work
        out |= {"destination": "project", "project_id": work.id}
    if args.day is not None:
        out["expected_on"] = args.day
    if args.note is not None:
        out["note"] = args.note
    return out


def _same_order(ask: Asker, data: OrderIn) -> OrderOut | None:
    """The draft this person has just had written with the same lines."""
    recent = ask.db.scalars(
        select(CrmOrder.id)
        .where(
            CrmOrder.status == "draft",
            CrmOrder.supplier_id == data.supplier_id,
            CrmOrder.destination == data.destination,
            CrmOrder.project_id == data.project_id,
            CrmOrder.created_by == ask.user.id,
            CrmOrder.created_at >= datetime.now(UTC) - _TWICE,
        )
        .order_by(CrmOrder.created_at.desc())
    ).all()
    wanted = [(x.label, x.quantity, x.unit_cost_cents) for x in data.lines]
    for order_id in recent:
        order = crm_orders.one_order(ask.db, order_id)
        if [(x.label, Decimal(x.quantity), x.unit_cost_cents) for x in order.lines] == wanted:
            return order
    return None


def _proposed(ask: Asker, order: OrderOut) -> ToolOut:
    """The draft on the screen, and the question: is it placed? The yes places it."""
    which: dict[str, Any] = {"step": "place", "what": ref_of(order.id)}
    asked = consent.hand_over(
        crm_acts.change_order(ask, arg.OrderStep(**which)), "change_order", **which
    )
    lines = [f"{x.label} × {quantity(x.quantity)}" for x in order.lines]
    unpriced = [x.label for x in order.lines if not x.unit_cost_cents]
    listed = ", ".join(lines[:6]) + (f" et {len(lines) - 6} autres" if len(lines) > 6 else "")
    known = said(
        fait=f"Le bon de commande est écrit, en brouillon : {listed}.",
        fournisseur=order.supplier.name,
        livraison=order.project.title if order.project else "au dépôt",
        attendue_le=long_day(order.expected_on),
        montant_ht=euros(order.total_ht_cents),
        lignes_sans_prix=unpriced or None,
    )
    return asked.model_copy(
        update={
            "facts": known | asked.facts,
            "open": f"/crm/commandes/{order.id}",
            "cards": [c.model_copy(update={"draft": True}) for c in asked.cards],
        }
    )


def _unknown_supplier(ask: Asker, name: str, picked: Picked) -> ToolOut | None:
    """None: the person said yes, the supplier is to be created with the order."""
    if picked.several:
        return doubt(name, picked)
    if picked.near:
        names = " ou ".join(i.title for i in picked.near)
        return ask_for(
            f"« {name} » n'est pas dans vos fournisseurs. C'est {names}, ou un nouveau à créer "
            "d'abord ?"
        )
    question = (
        f"{name} n'est pas dans vos fournisseurs : je crée sa fiche et j'écris le bon de commande ?"
    )
    return consent.first(ask, question, "order_supplier", normalize_name(name))


def _lines(
    ask: Asker, items: Sequence[arg.OrderItem], supplier: uuid.UUID | None
) -> tuple[list[_Line], list[str]]:
    lines = [_new_line(ask, item, supplier) for item in items if not item.remove]
    return lines, [x.question for x in lines if x.question]


def _of_articles(lines: Sequence[_Line]) -> uuid.UUID | None:
    """The one supplier the articles come from."""
    known = {x.article.supplier_id for x in lines if x.article and x.article.supplier_id}
    return known.pop() if len(known) == 1 else None


def write_order(ask: Asker, args: arg.NewOrder) -> ToolOut:
    if args.order is not None:
        return _corrected(ask, args, args.order)
    picked = pick(ask, args.supplier, ["supplier"]) if args.supplier else None
    supplier = picked.one.id if picked and picked.one else None
    lines, asked = _lines(ask, args.lines, supplier)
    if not lines:
        asked.append("Quels articles, et combien ?")
    if args.supplier is None:
        supplier = _of_articles(lines)
        if supplier is None:
            asked.insert(0, "À quel fournisseur ?")
    if asked:
        return ask_for(asked if len(asked) > 1 else asked[0])
    where = _where(ask, args)
    if isinstance(where, ToolOut):
        return where
    if supplier is None and picked is not None and args.supplier is not None:
        waits = _unknown_supplier(ask, args.supplier, picked)
        if waits is not None:
            return waits
        made = crm_suppliers.create_supplier(ask.db, ask.user, SupplierIn(name=args.supplier))
        supplier = made.id
    assert supplier is not None
    data = OrderIn(supplier_id=supplier, lines=[x.data for x in lines if x.data], **where)
    order = _same_order(ask, data)
    if order is None:
        order = crm_orders.write_draft(ask.db, ask.user, data)
        mark(ask, "crm_order", order.id, order.supplier.name)
        ask.db.commit()
    return _proposed(ask, order)


# ---------- a draft corrected ---------------------------------------------------------------


def _draft_named(ask: Asker, words: str) -> SearchItemOut | ToolOut:
    """The order named; among several, the one still in draft."""
    picked = pick(ask, words, ["order"])
    drafts = [i for i in picked.several if i.detail.startswith("brouillon")]
    if len(drafts) == 1:
        return drafts[0]
    return picked.one or doubt(words, picked)


def _corrected(ask: Asker, args: arg.NewOrder, words: str) -> ToolOut:
    item = _draft_named(ask, words)
    if isinstance(item, ToolOut):
        return item
    order = crm_orders.one_order(ask.db, item.id)
    if order.status != "draft":
        raise ApiError(409, "order_placed", crm_orders.ORDER_PLACED)
    supplier = order.supplier.id
    if args.supplier is not None:
        other = one_of(ask, args.supplier, ["supplier"])
        if isinstance(other, ToolOut):
            return other
        supplier = other.id
    lines = [
        OrderLineIn(**x.model_dump(include=set(OrderLineIn.model_fields))) for x in order.lines
    ]
    asked = []
    for change in args.lines:
        at = crm_acts.line_named([x.label for x in lines], change.article)
        if at is None and change.remove:
            asked.append(f"« {change.article} » : quelle ligne retirer ?")
        elif at is None:
            added = _new_line(ask, change, supplier)
            asked += [added.question] if added.question else []
            lines += [added.data] if added.data else []
        elif change.remove:
            del lines[at]
        else:
            price = _price(ask, change, lines[at].unit_cost_cents)
            now = {
                "quantity": change.quantity or lines[at].quantity,
                "unit_cost_cents": lines[at].unit_cost_cents if price is None else price,
            }
            lines[at] = lines[at].model_copy(update=now)
    where = _where(ask, args)
    if isinstance(where, ToolOut):
        return where
    if asked:
        return ask_for(asked if len(asked) > 1 else asked[0])
    if not (args.lines or where or args.supplier):
        return crm_acts.asks("Que faut-il changer sur ce bon de commande ?", item)
    kept: dict[str, Any] = {
        "supplier_id": supplier,
        "destination": order.destination,
        "project_id": order.project.id if order.project else None,
        "delivery_address": order.delivery_address,
        "expected_on": order.expected_on,
        "note": order.note,
        "lines": lines,
    }
    if where.get("destination") == "project":
        kept["delivery_address"] = None  # the address of the other work, filled on its page
    return _proposed(
        ask, crm_orders.update_draft(ask.db, ask.user, item.id, OrderIn(**kept | where))
    )
