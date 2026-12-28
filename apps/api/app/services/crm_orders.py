"""Orders to the suppliers (ADR-061): a draft without a number, then « Passer la commande »
gives it its number BC-AAAA-NNNN under the company's lock, and the worker makes the bon de
commande. A placed order keeps its lines; only the date wished and the note still change."""

import uuid
from collections.abc import Sequence
from datetime import date, timedelta
from decimal import Decimal

from sqlalchemy import case, func, select
from sqlalchemy.orm import Session

from app.core.errors import ApiError
from app.db.models import (
    AuditLog,
    CrmClient,
    CrmOrder,
    CrmOrderLine,
    CrmProduct,
    CrmProject,
    CrmSite,
    CrmSupplier,
    Organization,
    User,
)
from app.domain.crm import matches, within
from app.domain.crm_billing import line_total_cents
from app.domain.crm_logistics import order_status, stock_state, suggested_qty
from app.schemas.crm_logistics import (
    OrderIn,
    OrderLineOut,
    OrderNewIn,
    OrderOut,
    OrderProjectOut,
    OrderSupplierOut,
    OrderTermsIn,
    PreparedOut,
    ReceivedIn,
    ReceiveIn,
)
from app.services import credits, numbers
from app.services.crm_billing_settings import paris_today, settings_row
from app.services.crm_stock import move, qty
from app.services.crm_suppliers import usable_supplier
from app.workers.queue import JobQueue

ORDER_NOT_FOUND = "Commande introuvable."
ORDER_PLACED = (
    "Une commande passée ne change plus : seules la date souhaitée et la note se modifient."
)
ORDER_RECEIVED = "Une partie est reçue : clôturez la commande au lieu de l'annuler."
QUEUE_DOWN = "File d'attente indisponible : refaites le bon de commande."
OPEN = ("ordered", "partial")
ZERO = Decimal(0)


def get_order(db: Session, order_id: uuid.UUID) -> CrmOrder:
    order = db.get(CrmOrder, order_id)  # the session is scoped
    if order is None:
        raise ApiError(404, "not_found", ORDER_NOT_FOUND)
    return order


def audit(db: Session, user: User | None, action: str, order: CrmOrder) -> None:
    db.add(
        AuditLog(
            org_id=order.org_id,
            user_id=user.id if user else None,
            action=action,
            entity="crm_order",
            entity_id=order.id,
            meta={"number": order.number or "brouillon"},
        )
    )


def address_of(line: str | None, postal_code: str | None, city: str | None) -> str | None:
    """« 12 rue des Lilas, 69003 Lyon »; nothing when nothing is known."""
    town = " ".join(p for p in (postal_code, city) if p)
    text = ", ".join(p for p in (line, town) if p)
    return text or None


def is_late(order: CrmOrder, today: date) -> bool:
    return order.status in OPEN and order.expected_on is not None and order.expected_on < today


def _lines(db: Session, order_ids: Sequence[uuid.UUID]) -> dict[uuid.UUID, list[CrmOrderLine]]:
    found: dict[uuid.UUID, list[CrmOrderLine]] = {oid: [] for oid in order_ids}
    if order_ids:
        query = (
            select(CrmOrderLine)
            .where(CrmOrderLine.order_id.in_(order_ids))
            .order_by(CrmOrderLine.position)
        )
        for line in db.scalars(query):
            found[line.order_id].append(line)
    return found


def _outs(db: Session, orders: Sequence[CrmOrder], today: date) -> list[OrderOut]:
    lines = _lines(db, [o.id for o in orders])
    supplier_ids = {o.supplier_id for o in orders}
    suppliers = (
        {s.id: s for s in db.scalars(select(CrmSupplier).where(CrmSupplier.id.in_(supplier_ids)))}
        if supplier_ids
        else {}
    )
    project_ids = {o.project_id for o in orders if o.project_id}
    projects = (
        {p.id: p for p in db.scalars(select(CrmProject).where(CrmProject.id.in_(project_ids)))}
        if project_ids
        else {}
    )
    product_ids = {line.product_id for ls in lines.values() for line in ls if line.product_id}
    costs: dict[uuid.UUID, int | None] = {}
    if product_ids:
        query = select(CrmProduct.id, CrmProduct.cost_cents).where(CrmProduct.id.in_(product_ids))
        costs = {pid: cost for pid, cost in db.execute(query)}
    out = []
    for order in orders:
        supplier = suppliers[order.supplier_id]
        project = projects.get(order.project_id) if order.project_id else None
        mine = lines[order.id]
        out.append(
            OrderOut(
                id=order.id,
                number=order.number,
                status=order.status,
                late=is_late(order, today),
                supplier=OrderSupplierOut(id=supplier.id, name=supplier.name, email=supplier.email),
                destination=order.destination,
                project=OrderProjectOut(id=project.id, title=project.title) if project else None,
                ordered_on=order.ordered_on,
                expected_on=order.expected_on,
                delivery_address=order.delivery_address,
                note=order.note,
                closed_short=order.closed_short,
                sent_at=order.sent_at,
                sent_to=order.sent_to,
                sent_how=order.sent_how,
                file_status=order.file_status,
                file_error=order.file_error,
                total_ht_cents=order.total_ht_cents,
                lines=[
                    OrderLineOut(
                        id=line.id,
                        product_id=line.product_id,
                        label=line.label,
                        supplier_ref=line.supplier_ref,
                        unit=line.unit,
                        quantity=qty(line.quantity),
                        unit_cost_cents=line.unit_cost_cents,
                        received_qty=qty(line.received_qty),
                        total_cents=line_total_cents(line.quantity, line.unit_cost_cents),
                        product_cost_cents=costs.get(line.product_id) if line.product_id else None,
                    )
                    for line in mine
                ],
                lines_received=sum(1 for line in mine if line.received_qty >= line.quantity),
                created_at=order.created_at,
            )
        )
    return out


def order_out(db: Session, order: CrmOrder, today: date) -> OrderOut:
    return _outs(db, [order], today)[0]


def one_order(db: Session, order_id: uuid.UUID) -> OrderOut:
    return order_out(db, get_order(db, order_id), paris_today())


def list_orders(
    db: Session,
    status: str | None,
    today: date,
    q: str | None = None,
    start: date | None = None,
    end: date | None = None,
) -> list[OrderOut]:
    """Drafts first, then the newest number first. The words are looked for in the number, the
    supplier, the work and the articles; the dates are the day of the order."""
    query = select(CrmOrder).order_by(
        case((CrmOrder.status == "draft", 0), else_=1),
        CrmOrder.year.desc().nulls_last(),
        CrmOrder.seq.desc().nulls_last(),
        CrmOrder.created_at.desc(),
    )
    if status:
        wanted = ("draft", *OPEN) if status == "open" else (status,)
        query = query.where(CrmOrder.status.in_(wanted))
    return [
        o
        for o in _outs(db, list(db.scalars(query)), today)
        if within(o.ordered_on, start, end)
        and matches(
            q,
            [
                o.number,
                o.supplier.name,
                o.project.title if o.project else None,
                *(line.label for line in o.lines),
            ],
        )
    ]


def project_orders(db: Session, project_id: uuid.UUID, today: date) -> list[OrderOut]:
    """The orders delivered on a work (its page), drafts first then the newest."""
    if db.get(CrmProject, project_id) is None:
        raise ApiError(404, "not_found", "Chantier introuvable.")
    query = (
        select(CrmOrder)
        .where(CrmOrder.destination == "project", CrmOrder.project_id == project_id)
        .order_by(
            case((CrmOrder.status == "draft", 0), else_=1),
            CrmOrder.year.desc().nulls_last(),
            CrmOrder.seq.desc().nulls_last(),
            CrmOrder.created_at.desc(),
        )
    )
    return _outs(db, list(db.scalars(query)), today)


def on_order(db: Session) -> dict[uuid.UUID, Decimal]:
    """What is still to come to the depot, per article (orders placed, not fully received)."""
    rows = db.execute(
        select(
            CrmOrderLine.product_id,
            func.sum(CrmOrderLine.quantity - CrmOrderLine.received_qty),
        )
        .join(CrmOrder, CrmOrder.id == CrmOrderLine.order_id)
        .where(
            CrmOrder.destination == "depot",
            CrmOrder.status.in_(OPEN),
            CrmOrderLine.product_id.is_not(None),
        )
        .group_by(CrmOrderLine.product_id)
    )
    return {pid: Decimal(total) for pid, total in rows if pid is not None and total > 0}


# ---------- drafts ---------------------------------------------------------------------------


def _check_project(
    db: Session, destination: str, project_id: uuid.UUID | None
) -> CrmProject | None:
    if destination != "project":
        return None
    project = db.get(CrmProject, project_id) if project_id else None
    if project is None:
        raise ApiError(422, "unknown_project", "Chantier inconnu.")
    return project


def _project_address(db: Session, project: CrmProject) -> str | None:
    site = db.get(CrmSite, project.site_id) if project.site_id else None
    if site is not None:
        found = address_of(site.address_line, site.postal_code, site.city)
        if found:
            return found
    client = db.get(CrmClient, project.client_id)
    return address_of(client.address_line, client.postal_code, client.city) if client else None


def _depot_address(db: Session, org_id: uuid.UUID) -> str | None:
    last = db.scalar(
        select(CrmOrder.delivery_address)
        .where(
            CrmOrder.destination == "depot",
            CrmOrder.seq.is_not(None),
            CrmOrder.delivery_address.is_not(None),
        )
        .order_by(CrmOrder.year.desc(), CrmOrder.seq.desc())
        .limit(1)
    )
    if last:
        return last
    org = db.get_one(Organization, org_id)
    return address_of(org.address_line, org.postal_code, org.city)


def _draft_row(
    db: Session,
    user: User,
    supplier: CrmSupplier,
    project: CrmProject | None,
    today: date,
) -> CrmOrder:
    """A new draft with its proposed address and date; flushed, not committed."""
    order = CrmOrder(
        org_id=user.org_id,
        supplier_id=supplier.id,
        destination="project" if project else "depot",
        project_id=project.id if project else None,
        delivery_address=(
            _project_address(db, project) if project else _depot_address(db, user.org_id)
        ),
        expected_on=(
            today + timedelta(days=supplier.delay_days) if supplier.delay_days is not None else None
        ),
        created_by=user.id,
    )
    db.add(order)
    db.flush()
    audit(db, user, "order_create", order)
    return order


def new_draft(db: Session, user: User, data: OrderNewIn) -> OrderOut:
    supplier = usable_supplier(db, data.supplier_id)
    project = _check_project(db, data.destination, data.project_id)
    today = paris_today()
    order = _draft_row(db, user, supplier, project, today)
    db.commit()
    return order_out(db, order, today)


def write_draft(db: Session, user: User, data: OrderIn) -> OrderOut:
    """A draft with its lines, at once; the address and the date proposed when none is given."""
    supplier = usable_supplier(db, data.supplier_id)
    project = _check_project(db, data.destination, data.project_id)
    order = _draft_row(db, user, supplier, project, paris_today())
    proposed = {
        "delivery_address": data.delivery_address or order.delivery_address,
        "expected_on": data.expected_on or order.expected_on,
    }
    return update_draft(db, user, order.id, data.model_copy(update=proposed))


def _draft_only(order: CrmOrder) -> None:
    if order.status != "draft":
        raise ApiError(409, "order_placed", ORDER_PLACED)


def update_draft(db: Session, user: User, order_id: uuid.UUID, data: OrderIn) -> OrderOut:
    order = get_order(db, order_id)
    _draft_only(order)
    if data.supplier_id != order.supplier_id:
        usable_supplier(db, data.supplier_id)
    project = _check_project(db, data.destination, data.project_id)
    product_ids = {line.product_id for line in data.lines if line.product_id}
    if product_ids:
        known = set(
            db.scalars(
                select(CrmProduct.id).where(
                    CrmProduct.id.in_(product_ids), CrmProduct.archived_at.is_(None)
                )
            )
        )
        if known != product_ids:
            raise ApiError(422, "unknown_product", "Produit inconnu.")
    order.supplier_id = data.supplier_id
    order.destination = data.destination
    order.project_id = project.id if project else None
    order.delivery_address = data.delivery_address
    order.expected_on = data.expected_on
    order.note = data.note
    for old in _lines(db, [order.id])[order.id]:
        db.delete(old)
    db.flush()
    for position, line in enumerate(data.lines):
        db.add(
            CrmOrderLine(
                org_id=order.org_id,
                order_id=order.id,
                position=position,
                product_id=line.product_id,
                label=line.label,
                supplier_ref=line.supplier_ref,
                unit=line.unit,
                quantity=line.quantity,
                unit_cost_cents=line.unit_cost_cents,
            )
        )
    order.total_ht_cents = sum(
        line_total_cents(line.quantity, line.unit_cost_cents) for line in data.lines
    )
    db.commit()
    return order_out(db, order, paris_today())


def delete_draft(db: Session, user: User, order_id: uuid.UUID) -> None:
    order = get_order(db, order_id)
    if order.status != "draft":
        raise ApiError(409, "order_placed", "Une commande passée ne se supprime pas : annulez-la.")
    audit(db, user, "order_delete", order)
    db.delete(order)
    db.commit()


# ---------- placing, terms, cancel ----------------------------------------------------------


def queue_file(db: Session, order: CrmOrder, queue: JobQueue) -> None:
    """Ask the worker for the bon de commande; a queue down leaves the order placed."""
    order.file_status = "making"
    order.file_error = None
    db.commit()
    try:
        queue.enqueue_order_file(order.id)
    except Exception:  # noqa: BLE001 — Redis down: the order stays placed, file to redo
        order.file_status = "error"
        order.file_error = QUEUE_DOWN
        db.commit()


def place(db: Session, user: User, order_id: uuid.UUID, queue: JobQueue) -> OrderOut:
    credits.lock_org(db, user.org_id)  # one number at a time per company
    order = get_order(db, order_id)
    if order.status != "draft":
        raise ApiError(409, "order_placed", "Cette commande est déjà passée.")
    lines = _lines(db, [order.id])[order.id]
    if not lines:
        raise ApiError(422, "empty_order", "Ajoutez au moins une ligne.")
    usable_supplier(db, order.supplier_id)
    _check_project(db, order.destination, order.project_id)
    today = paris_today()
    order.year = today.year
    settings = settings_row(db, order.org_id)
    order.seq, order.number = numbers.upcoming(db, settings, "order", today.year)
    order.ordered_on = today
    order.status = "ordered"
    order.total_ht_cents = sum(line_total_cents(ln.quantity, ln.unit_cost_cents) for ln in lines)
    audit(db, user, "order_place", order)
    queue_file(db, order, queue)
    return order_out(db, order, today)


def set_terms(
    db: Session, user: User, order_id: uuid.UUID, data: OrderTermsIn, queue: JobQueue
) -> OrderOut:
    """The date wished and the note; a bon de commande not sent yet is made again with them."""
    order = get_order(db, order_id)
    changed = (order.expected_on, order.note) != (data.expected_on, data.note)
    order.expected_on = data.expected_on
    order.note = data.note
    db.commit()
    if changed and order.status in OPEN and order.sent_at is None:
        queue_file(db, order, queue)
    return order_out(db, order, paris_today())


def cancel(db: Session, user: User, order_id: uuid.UUID) -> OrderOut:
    order = get_order(db, order_id)
    if order.status == "draft":
        raise ApiError(409, "order_draft", "Un brouillon se supprime.")
    if order.status in ("partial", "received") or any(
        line.received_qty > ZERO for line in _lines(db, [order.id])[order.id]
    ):
        raise ApiError(409, "order_received", ORDER_RECEIVED)
    if order.status != "cancelled":
        order.status = "cancelled"
        audit(db, user, "order_cancel", order)
        db.commit()
    return order_out(db, order, paris_today())


# ---------- reception -----------------------------------------------------------------------


def _open(order: CrmOrder) -> None:
    if order.status not in OPEN:
        raise ApiError(409, "not_open", "Cette commande n'attend plus de livraison.")


def _plain(value: Decimal) -> str:
    """« 7 », « 2,5 »: a quantity as the user says it."""
    text = format(value.normalize(), "f")
    return text.replace(".", ",")


def _stocked(db: Session, order: CrmOrder, line: CrmOrderLine) -> CrmProduct | None:
    """The article whose stock a line moves: an article's line on an order to the depot (the
    equipment is only counted)."""
    if order.destination != "depot" or line.product_id is None:
        return None
    product = db.get(CrmProduct, line.product_id)
    return product if product is not None and product.kind == "product" else None


def _restatus(order: CrmOrder, lines: Sequence[CrmOrderLine]) -> None:
    """From the lines; an order closed short stays closed while something of it came."""
    found = order_status([(ln.quantity, ln.received_qty) for ln in lines])
    if found == "partial" and order.closed_short:
        found = "received"
    order.status = found
    if found == "ordered":
        order.closed_short = False


def receive(db: Session, user: User, order_id: uuid.UUID, data: ReceiveIn) -> OrderOut:
    """« Reçu aujourd'hui », line by line; nothing is recorded when one line is over its rest."""
    order = get_order(db, order_id)
    _open(order)
    lines = _lines(db, [order.id])[order.id]
    by_id = {line.id: line for line in lines}
    wanted: dict[uuid.UUID, Decimal] = {}
    for item in data.lines:
        if item.line_id not in by_id:
            raise ApiError(422, "unknown_line", "Ligne inconnue sur cette commande.")
        wanted[item.line_id] = wanted.get(item.line_id, ZERO) + item.quantity
    for line_id, quantity in wanted.items():
        line = by_id[line_id]
        left = line.quantity - line.received_qty
        if quantity > left:
            raise ApiError(422, "too_much", f"Il reste {_plain(left)} à recevoir sur cette ligne.")
    for line_id, quantity in wanted.items():
        line = by_id[line_id]
        line.received_qty = line.received_qty + quantity
        product = _stocked(db, order, line)
        if product is not None:
            move(db, product, "received", quantity, user_id=user.id, order_line_id=line.id)
    for line_id in set(data.update_cost_line_ids):
        priced = by_id.get(line_id)
        if priced is not None and priced.product_id is not None:
            article = db.get(CrmProduct, priced.product_id)
            if article is not None:
                article.cost_cents = priced.unit_cost_cents
    _restatus(order, lines)
    audit(db, user, "order_receive", order)
    db.commit()
    return order_out(db, order, paris_today())


def correct_received(
    db: Session, user: User, order_id: uuid.UUID, line_id: uuid.UUID, data: ReceivedIn
) -> OrderOut:
    """A typing error on a reception: the line takes the right quantity, the stock the gap."""
    order = get_order(db, order_id)
    if order.status in ("draft", "cancelled"):
        raise ApiError(409, "not_open", "Cette commande n'a rien reçu.")
    lines = _lines(db, [order.id])[order.id]
    line = next((ln for ln in lines if ln.id == line_id), None)
    if line is None:
        raise ApiError(404, "not_found", "Ligne introuvable.")
    if data.received_qty > line.quantity:
        raise ApiError(422, "too_much", f"Cette ligne compte {_plain(line.quantity)} au plus.")
    gap = data.received_qty - line.received_qty
    if gap != 0:
        line.received_qty = data.received_qty
        product = _stocked(db, order, line)
        if product is not None:
            move(db, product, "received", gap, user_id=user.id, order_line_id=line.id)
        _restatus(order, lines)
        audit(db, user, "order_correct", order)
        db.commit()
    return order_out(db, order, paris_today())


def close(db: Session, user: User, order_id: uuid.UUID) -> OrderOut:
    """« Clore »: the rest of an order delivered in part will not come."""
    order = get_order(db, order_id)
    if order.status != "partial":
        raise ApiError(409, "not_partial", "Seule une commande livrée en partie se clôt.")
    order.status = "received"
    order.closed_short = True
    audit(db, user, "order_close", order)
    db.commit()
    return order_out(db, order, paris_today())


def project_purchases(db: Session, project_ids: Sequence[uuid.UUID]) -> dict[uuid.UUID, int]:
    """What the work's orders cost, in cents HT: what was received, at the order's price."""
    if not project_ids:
        return {}
    rows = db.execute(
        select(CrmOrder.project_id, CrmOrderLine.received_qty, CrmOrderLine.unit_cost_cents)
        .join(CrmOrder, CrmOrder.id == CrmOrderLine.order_id)
        .where(
            CrmOrder.destination == "project",
            CrmOrder.project_id.in_(project_ids),
            CrmOrder.status != "cancelled",
            CrmOrderLine.received_qty > 0,
        )
    )
    found: dict[uuid.UUID, int] = {}
    for project_id, received, cost in rows:
        if project_id is not None:
            found[project_id] = found.get(project_id, 0) + line_total_cents(received, cost)
    return found


# ---------- « Préparer les commandes » -----------------------------------------------------

MAX_LINES = 100


def prepare(db: Session, user: User) -> PreparedOut:
    """One draft per supplier with articles « à commander »: its latest draft to the depot is
    completed (a line already there keeps its quantity), or a new one is made. The articles to
    order without a supplier (or with an archived one) are named apart."""
    from app.services.crm_picks import needs

    today = paris_today()
    need, coming = needs(db, today), on_order(db)
    products = list(
        db.scalars(
            select(CrmProduct)
            .where(CrmProduct.archived_at.is_(None), CrmProduct.kind == "product")
            .order_by(func.lower(CrmProduct.name))
        )
    )
    suppliers = {
        s.id: s for s in db.scalars(select(CrmSupplier).where(CrmSupplier.archived_at.is_(None)))
    }
    wanted: dict[uuid.UUID, list[tuple[CrmProduct, Decimal]]] = {}
    without: list[str] = []
    for p in products:
        n, o = need.get(p.id, ZERO), coming.get(p.id, ZERO)
        if stock_state(p.kind, p.stock_qty, n, o, p.alert_qty) != "to_order":
            continue
        if p.supplier_id is None or p.supplier_id not in suppliers:
            without.append(p.name)
            continue
        quantity = suggested_qty(p.stock_qty, n, o, p.alert_qty, p.reorder_qty)
        if quantity > 0:
            wanted.setdefault(p.supplier_id, []).append((p, quantity))
    touched: list[CrmOrder] = []
    for supplier_id in sorted(wanted, key=lambda sid: suppliers[sid].name.lower()):
        order = db.scalar(
            select(CrmOrder)
            .where(
                CrmOrder.supplier_id == supplier_id,
                CrmOrder.status == "draft",
                CrmOrder.destination == "depot",
            )
            .order_by(CrmOrder.created_at.desc())
            .limit(1)
        )
        if order is None:
            order = _draft_row(db, user, suppliers[supplier_id], None, today)
        lines = _lines(db, [order.id])[order.id]
        present = {line.product_id for line in lines if line.product_id}
        position = max((line.position for line in lines), default=-1) + 1
        for p, quantity in wanted[supplier_id]:
            if p.id in present or len(lines) >= MAX_LINES:
                continue
            line = CrmOrderLine(
                org_id=order.org_id,
                order_id=order.id,
                position=position,
                product_id=p.id,
                label=p.name,
                supplier_ref=p.supplier_ref,
                unit=p.unit,
                quantity=quantity,
                unit_cost_cents=p.cost_cents or 0,
            )
            db.add(line)
            lines.append(line)
            position += 1
        order.total_ht_cents = sum(
            line_total_cents(line.quantity, line.unit_cost_cents) for line in lines
        )
        audit(db, user, "order_prepare", order)
        touched.append(order)
    db.commit()
    return PreparedOut(orders=_outs(db, touched, today), without_supplier=without)
