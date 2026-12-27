"""The depot's stock (ADR-061): the articles' quantities and their moves. Every change of a
quantity is a move, written under the article's row lock; the stock may go below zero (what
an agent loaded existed): it is then « à compter »."""

import uuid
from collections.abc import Sequence
from datetime import UTC, date, datetime
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.errors import ApiError
from app.db.models import (
    AuditLog,
    CrmAgent,
    CrmOrder,
    CrmOrderLine,
    CrmProduct,
    CrmStockMove,
    CrmSupplier,
    CrmVisit,
    User,
)
from app.domain.crm_logistics import stock_state, suggested_qty
from app.schemas.crm_execution import ProductOut
from app.schemas.crm_logistics import (
    AdjustIn,
    CountIn,
    InventoryIn,
    InventoryOut,
    MoveOut,
    MovesOut,
    StockOut,
    StockRowOut,
)
from app.services import profile_sources

PRODUCT_NOT_FOUND = "Produit introuvable."
UNKNOWN_SUPPLIER = "Fournisseur inconnu."
EQUIPMENT = "Le matériel ne se corrige qu'en le comptant."
MOVES_PAGE = 50
CENT = Decimal("0.01")
ZERO = Decimal(0)
# the moves equipment never has: it is only counted
PRODUCT_ONLY = ("received", "loaded", "returned", "adjust")


def qty(value: Decimal) -> str:
    """A quantity as text, always two decimals (« 12.00 »)."""
    return format(value.quantize(CENT), "f")


def product_out(product: CrmProduct, supplier_name: str | None = None) -> ProductOut:
    return ProductOut(
        id=product.id,
        name=product.name,
        unit=product.unit,
        cost_cents=product.cost_cents,
        price_cents=product.price_cents,
        archived=product.archived_at is not None,
        kind=product.kind,
        supplier_id=product.supplier_id,
        supplier_name=supplier_name,
        supplier_ref=product.supplier_ref,
        storage=product.storage,
        stock_qty=qty(product.stock_qty),
        alert_qty=qty(product.alert_qty) if product.alert_qty is not None else None,
        reorder_qty=qty(product.reorder_qty) if product.reorder_qty is not None else None,
        brand=product.brand,
        model=product.model,
        usage=product.usage,
        standard=product.standard,
        sheet_file_id=product.sheet_file_id,
        sheet_date=product.sheet_date,
        category=product.category,
        noise_db=product.noise_db,
        last_check_on=product.last_check_on,
        ownership=product.ownership,
    )


def supplier_names(db: Session, products: Sequence[CrmProduct]) -> dict[uuid.UUID, str]:
    ids = {p.supplier_id for p in products if p.supplier_id}
    if not ids:
        return {}
    return {s.id: s.name for s in db.scalars(select(CrmSupplier).where(CrmSupplier.id.in_(ids)))}


def one_product_out(db: Session, product: CrmProduct) -> ProductOut:
    names = supplier_names(db, [product])
    return product_out(product, names.get(product.supplier_id) if product.supplier_id else None)


def get_product(db: Session, product_id: uuid.UUID) -> CrmProduct:
    product = db.get(CrmProduct, product_id)  # the session is scoped
    if product is None:
        raise ApiError(404, "not_found", PRODUCT_NOT_FOUND)
    return product


def check_supplier(db: Session, supplier_id: uuid.UUID | None) -> None:
    if supplier_id is None:
        return
    supplier = db.get(CrmSupplier, supplier_id)
    if supplier is None or supplier.archived_at is not None:
        raise ApiError(422, "unknown_supplier", UNKNOWN_SUPPLIER)


def move(
    db: Session,
    product: CrmProduct,
    kind: str,
    quantity: Decimal,
    *,
    user_id: uuid.UUID | None = None,
    agent_id: uuid.UUID | None = None,
    visit_id: uuid.UUID | None = None,
    order_line_id: uuid.UUID | None = None,
    note: str | None = None,
) -> CrmStockMove:
    """Adds ``quantity`` (signed) to the article's stock and writes the move; no commit."""
    if product.kind == "equipment" and kind in PRODUCT_ONLY:
        raise ValueError(f"equipment has no {kind} move")
    locked = db.scalars(
        select(CrmProduct).where(CrmProduct.id == product.id).with_for_update()
    ).one()
    locked.stock_qty = locked.stock_qty + quantity
    row = CrmStockMove(
        org_id=product.org_id,
        product_id=product.id,
        kind=kind,
        quantity=quantity,
        user_id=user_id,
        agent_id=agent_id,
        visit_id=visit_id,
        order_line_id=order_line_id,
        note=note,
    )
    db.add(row)
    db.flush()
    if product.kind == "equipment":  # how many the profile says (ADR-099)
        profile_sources.sync_product(db, locked)
    return row


def _audit(db: Session, user: User, action: str, product: CrmProduct, meta: dict[str, str]) -> None:
    db.add(
        AuditLog(
            org_id=product.org_id,
            user_id=user.id,
            action=action,
            entity="crm_product",
            entity_id=product.id,
            meta={"name": product.name, **meta},
        )
    )


def count_to(db: Session, user: User, product: CrmProduct, counted: Decimal) -> bool:
    """The counted quantity becomes the stock: a « count » move of the difference (none when
    it is already right). Returns whether it changed; no commit."""
    db.refresh(product, with_for_update=True)
    difference = counted - product.stock_qty
    if difference == 0:
        return False
    move(db, product, "count", difference, user_id=user.id)
    return True


def count(db: Session, user: User, product_id: uuid.UUID, data: CountIn) -> ProductOut:
    product = get_product(db, product_id)
    if count_to(db, user, product, data.quantity):
        _audit(db, user, "stock_count", product, {"quantity": qty(data.quantity)})
    db.commit()
    return one_product_out(db, product)


def inventory(db: Session, user: User, data: InventoryIn) -> InventoryOut:
    """Every counted article at once; an unknown one stops it all (404)."""
    products = [(get_product(db, line.product_id), line.quantity) for line in data.counts]
    changed = sum(1 for product, counted in products if count_to(db, user, product, counted))
    if products:
        _audit(db, user, "stock_inventory", products[0][0], {"changed": str(changed)})
    db.commit()
    return InventoryOut(changed=changed)


def adjust(db: Session, user: User, product_id: uuid.UUID, data: AdjustIn) -> ProductOut:
    product = get_product(db, product_id)
    if product.kind == "equipment":
        raise ApiError(422, "equipment", EQUIPMENT)
    move(db, product, "adjust", data.quantity, user_id=user.id, note=data.note)
    _audit(db, user, "stock_adjust", product, {"quantity": qty(data.quantity), "note": data.note})
    db.commit()
    return one_product_out(db, product)


def _visit_texts(db: Session, visit_ids: set[uuid.UUID]) -> dict[uuid.UUID, str]:
    from app.services.crm_visits import visits_out

    visits = list(db.scalars(select(CrmVisit).where(CrmVisit.id.in_(visit_ids))))
    if not visits:
        return {}
    return {
        v.id: f"Passage du {v.day.strftime('%d/%m')} chez {v.client_name}"
        for v in visits_out(db, visits, datetime.now(UTC))
    }


def _what(row: CrmStockMove, orders: dict[uuid.UUID, str], visits: dict[uuid.UUID, str]) -> str:
    if row.kind == "received":
        number = orders.get(row.order_line_id) if row.order_line_id else None
        return f"Commande {number}" if number else "Commande"
    if row.kind in ("loaded", "returned"):
        text = visits.get(row.visit_id) if row.visit_id else None
        return text or "Passage supprimé"
    if row.kind == "count":
        return "Inventaire"
    return row.note or "Correction"


def moves(db: Session, product_id: uuid.UUID, before: datetime | None) -> MovesOut:
    product = get_product(db, product_id)
    query = select(CrmStockMove).where(CrmStockMove.product_id == product.id)
    if before is not None:
        query = query.where(CrmStockMove.created_at < before)
    rows = list(
        db.scalars(
            query.order_by(CrmStockMove.created_at.desc(), CrmStockMove.id.desc()).limit(
                MOVES_PAGE + 1
            )
        )
    )
    more, rows = len(rows) > MOVES_PAGE, rows[:MOVES_PAGE]
    line_ids = {r.order_line_id for r in rows if r.order_line_id}
    orders = {
        line_id: number
        for line_id, number in db.execute(
            select(CrmOrderLine.id, CrmOrder.number)
            .join(CrmOrder, CrmOrder.id == CrmOrderLine.order_id)
            .where(CrmOrderLine.id.in_(line_ids))
        )
        if number
    }
    visits = _visit_texts(db, {r.visit_id for r in rows if r.visit_id})
    users = {
        u.id: u.full_name or u.email
        for u in db.scalars(select(User).where(User.id.in_({r.user_id for r in rows if r.user_id})))
    }
    agents = {
        a.id: a.name
        for a in db.scalars(
            select(CrmAgent).where(CrmAgent.id.in_({r.agent_id for r in rows if r.agent_id}))
        )
    }
    return MovesOut(
        items=[
            MoveOut(
                id=r.id,
                created_at=r.created_at,
                kind=r.kind,
                quantity=qty(r.quantity),
                what=_what(r, orders, visits),
                who=(agents.get(r.agent_id) if r.agent_id else None)
                or (users.get(r.user_id) if r.user_id else None),
            )
            for r in rows
        ],
        more=more,
    )


# ---------- the stock page -------------------------------------------------------------------


def stock_list(db: Session, filter: str, today: date) -> StockOut:
    """Every article with the week's need, what is on order, its state and, to order, the
    quantity proposed; the three counts over the articles in use."""
    from app.services.crm_orders import on_order
    from app.services.crm_picks import needs

    products = list(db.scalars(select(CrmProduct).order_by(func.lower(CrmProduct.name))))
    need = needs(db, today)
    coming = on_order(db)
    names = supplier_names(db, products)
    rows: list[StockRowOut] = []
    counts = {"articles": 0, "to_order": 0, "to_count": 0}
    for p in products:
        wanted, ordered = need.get(p.id, ZERO), coming.get(p.id, ZERO)
        state = stock_state(p.kind, p.stock_qty, wanted, ordered, p.alert_qty)
        archived = p.archived_at is not None
        if not archived:
            counts["articles"] += 1
            if state != "ok":
                counts[state] += 1
        keep = {
            "all": not archived,
            "order": not archived and state == "to_order",
            "count": not archived and state == "to_count",
            "equipment": not archived and p.kind == "equipment",
            "archived": archived,
        }[filter]
        if not keep:
            continue
        suggested = (
            suggested_qty(p.stock_qty, wanted, ordered, p.alert_qty, p.reorder_qty)
            if state == "to_order"
            else None
        )
        rows.append(
            StockRowOut(
                product=product_out(p, names.get(p.supplier_id) if p.supplier_id else None),
                need=qty(wanted),
                on_order=qty(ordered),
                state=state,
                suggested=qty(suggested) if suggested is not None else None,
            )
        )
    return StockOut(rows=rows, **counts)
