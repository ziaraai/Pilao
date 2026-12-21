"""The lists « à emporter » (ADR-061): each contract or work has a list (with a rhythm per
line), each visit gets its lines from it, the agent loads them at the depot."""

import calendar
import uuid
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

from sqlalchemy import ColumnElement, delete, func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import InstrumentedAttribute, Session

from app.core.errors import ApiError
from app.db.models import (
    AuditLog,
    CrmAgent,
    CrmPickExtra,
    CrmPickItem,
    CrmPickLoad,
    CrmProduct,
    CrmStockMove,
    CrmVisit,
    CrmVisitAgent,
    User,
)
from app.domain.crm_logistics import carrying_visits, storage_key
from app.schemas.crm_execution import VisitOut
from app.schemas.crm_logistics import (
    DayLoadIn,
    ExtraIn,
    PickDayCountOut,
    PickDayOut,
    PickItemOut,
    PickItemsIn,
    PickLineOut,
    PickListOut,
    PickPartOut,
    PickVisitOut,
    VisitPickOut,
)
from app.services.crm_contracts import get_contract
from app.services.crm_projects import get_project
from app.services.crm_stock import move, qty

MAX_EXTRAS = 30  # lines added by the office on one visit
ZERO = Decimal(0)
Owner = tuple[str, uuid.UUID]  # ("contract" | "project", id)


def items_of(
    db: Session, *, contract_id: uuid.UUID | None = None, project_id: uuid.UUID | None = None
) -> list[CrmPickItem]:
    """The list of a contract or of a work, in its order."""
    query = select(CrmPickItem).order_by(CrmPickItem.position)
    if contract_id is not None:
        query = query.where(CrmPickItem.contract_id == contract_id)
    else:
        query = query.where(CrmPickItem.project_id == project_id)
    return list(db.scalars(query))


def _items_out(db: Session, items: list[CrmPickItem]) -> list[PickItemOut]:
    ids = {i.product_id for i in items}
    products = (
        {p.id: p for p in db.scalars(select(CrmProduct).where(CrmProduct.id.in_(ids)))}
        if ids
        else {}
    )
    return [
        PickItemOut(
            id=i.id,
            product_id=i.product_id,
            product_name=products[i.product_id].name,
            unit=products[i.product_id].unit,
            kind=products[i.product_id].kind,
            quantity=qty(i.quantity),
            rhythm=i.rhythm,
        )
        for i in items
    ]


def _owner(
    db: Session, contract_id: uuid.UUID | None, project_id: uuid.UUID | None
) -> tuple[uuid.UUID, str]:
    """Checks the contract or the work is the company's: (its id, the audit entity)."""
    if contract_id is not None:
        return get_contract(db, contract_id).id, "crm_contract"
    assert project_id is not None
    return get_project(db, project_id).id, "crm_project"


def list_items(
    db: Session, *, contract_id: uuid.UUID | None = None, project_id: uuid.UUID | None = None
) -> list[PickItemOut]:
    _owner(db, contract_id, project_id)
    return _items_out(db, items_of(db, contract_id=contract_id, project_id=project_id))


def set_items(
    db: Session,
    user: User,
    data: PickItemsIn,
    *,
    contract_id: uuid.UUID | None = None,
    project_id: uuid.UUID | None = None,
) -> list[PickItemOut]:
    """Replaces the whole list, in the order given."""
    owner, entity = _owner(db, contract_id, project_id)
    wanted = {item.product_id for item in data.items}
    if wanted:
        known = set(
            db.scalars(
                select(CrmProduct.id).where(
                    CrmProduct.id.in_(wanted), CrmProduct.archived_at.is_(None)
                )
            )
        )
        if known != wanted:
            raise ApiError(422, "unknown_product", "Produit inconnu.")
    column = CrmPickItem.contract_id if contract_id is not None else CrmPickItem.project_id
    db.execute(delete(CrmPickItem).where(column == owner))
    for position, item in enumerate(data.items):
        db.add(
            CrmPickItem(
                org_id=user.org_id,
                contract_id=contract_id,
                project_id=project_id,
                product_id=item.product_id,
                quantity=item.quantity,
                rhythm=item.rhythm,
                position=position,
            )
        )
    db.add(
        AuditLog(
            org_id=user.org_id,
            user_id=user.id,
            action="pick_list",
            entity=entity,
            entity_id=owner,
            meta={"lines": str(len(data.items))},
        )
    )
    db.commit()
    return list_items(db, contract_id=contract_id, project_id=project_id)


# ---------- the lines of a visit ------------------------------------------------------------


@dataclass
class Line:
    """One article on a visit's list: what it adds up to, where it comes from, what was loaded."""

    product: CrmProduct
    quantity: Decimal = ZERO
    sources: list[str] = field(default_factory=list)
    added_ids: list[uuid.UUID] = field(default_factory=list)
    missing_ids: list[uuid.UUID] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    load: CrmPickLoad | None = None
    returned: Decimal = ZERO

    def add(self, quantity: Decimal, source: str, note: str | None = None) -> None:
        self.quantity += quantity
        if source not in self.sources:
            self.sources.append(source)
        if note and note not in self.notes:
            self.notes.append(note)


def owner_of(visit: CrmVisit) -> Owner | None:
    if visit.contract_id is not None:
        return ("contract", visit.contract_id)
    if visit.project_id is not None:
        return ("project", visit.project_id)
    return None


def _owner_filter(
    column_contract: InstrumentedAttribute[uuid.UUID | None],
    column_project: InstrumentedAttribute[uuid.UUID | None],
    owners: set[Owner],
) -> ColumnElement[bool]:
    contracts = [oid for kind, oid in owners if kind == "contract"]
    projects = [oid for kind, oid in owners if kind == "project"]
    return or_(column_contract.in_(contracts), column_project.in_(projects))


def _row_owner(contract_id: uuid.UUID | None, project_id: uuid.UUID | None) -> Owner:
    if contract_id is not None:
        return ("contract", contract_id)
    assert project_id is not None
    return ("project", project_id)


def _span(days: Sequence[date]) -> tuple[date, date]:
    """From the start of the first day's ISO week or month to the end of the last one's."""
    first, last = min(days), max(days)
    start = min(first - timedelta(days=first.weekday()), first.replace(day=1))
    month_end = last.replace(day=calendar.monthrange(last.year, last.month)[1])
    end = max(last + timedelta(days=6 - last.weekday()), month_end)
    return start, end


def _ordered(visits: Sequence[CrmVisit]) -> list[tuple[uuid.UUID, date]]:
    rows = sorted(visits, key=lambda v: (v.day, v.start_time, v.created_at, v.id))
    return [(v.id, v.day) for v in rows]


def visit_lines(
    db: Session, visits: Sequence[CrmVisit], today: date
) -> dict[uuid.UUID, list[Line]]:
    """The lines of each visit (§ 7.2), computed when read: the list's lines falling on it
    (by their rhythm), the lines the office added, the missing of its contract or work not yet
    loaded (on the first planned visit from today), and every load (even when the article is
    no longer asked)."""
    out: dict[uuid.UUID, dict[uuid.UUID, Line]] = {v.id: {} for v in visits}
    if not visits:
        return {}
    owners = {o for v in visits if (o := owner_of(v)) is not None}
    visit_ids = [v.id for v in visits]
    products: dict[uuid.UUID, CrmProduct] = {}
    wanted: set[uuid.UUID] = set()
    items: list[CrmPickItem] = []
    extras: list[CrmPickExtra] = []
    if owners:
        items = list(
            db.scalars(
                select(CrmPickItem)
                .where(_owner_filter(CrmPickItem.contract_id, CrmPickItem.project_id, owners))
                .order_by(CrmPickItem.position)
            )
        )
        extras = list(
            db.scalars(
                select(CrmPickExtra)
                .where(
                    CrmPickExtra.kind == "missing",
                    _owner_filter(CrmPickExtra.contract_id, CrmPickExtra.project_id, owners),
                    or_(
                        CrmPickExtra.loaded_visit_id.is_(None),
                        CrmPickExtra.loaded_visit_id.in_(visit_ids),
                    ),
                )
                .order_by(CrmPickExtra.created_at)
            )
        )
    added = list(
        db.scalars(
            select(CrmPickExtra)
            .where(CrmPickExtra.kind == "added", CrmPickExtra.visit_id.in_(visit_ids))
            .order_by(CrmPickExtra.created_at)
        )
    )
    loads = list(db.scalars(select(CrmPickLoad).where(CrmPickLoad.visit_id.in_(visit_ids))))
    wanted |= {i.product_id for i in items} | {e.product_id for e in extras + added}
    wanted |= {ld.product_id for ld in loads}
    if wanted:
        products = {
            p.id: p for p in db.scalars(select(CrmProduct).where(CrmProduct.id.in_(wanted)))
        }

    def line(visit_id: uuid.UUID, product_id: uuid.UUID) -> Line:
        lines = out[visit_id]
        if product_id not in lines:
            lines[product_id] = Line(product=products[product_id])
        return lines[product_id]

    live = {v.id: v for v in visits if v.status != "cancelled"}
    # the list's lines, by rhythm, over every visit of the owner in the weeks/months read
    by_owner: dict[Owner, list[CrmPickItem]] = {}
    for item in items:
        by_owner.setdefault(_row_owner(item.contract_id, item.project_id), []).append(item)
    if by_owner and live:
        start, end = _span([v.day for v in live.values()])
        around = list(
            db.scalars(
                select(CrmVisit).where(
                    CrmVisit.status != "cancelled",
                    CrmVisit.day.between(start, end),
                    _owner_filter(CrmVisit.contract_id, CrmVisit.project_id, set(by_owner)),
                )
            )
        )
        siblings: dict[Owner, list[CrmVisit]] = {}
        for v in around:
            if (o := owner_of(v)) is not None:
                siblings.setdefault(o, []).append(v)
        for owner, owned in by_owner.items():
            ordered = _ordered(siblings.get(owner, []))
            for item in owned:
                for visit_id in carrying_visits(ordered, item.rhythm) & live.keys():
                    line(visit_id, item.product_id).add(item.quantity, "item")
    for extra in added:
        if extra.visit_id in live:
            got = line(extra.visit_id, extra.product_id)
            got.add(extra.quantity, "added", extra.note)
            got.added_ids.append(extra.id)
    # the missing: settled ones stay where loaded; open ones go to the next planned visit
    open_owners = {_row_owner(e.contract_id, e.project_id) for e in extras if not e.loaded_visit_id}
    planned = _planned(db, open_owners, today)
    for extra in extras:
        target = extra.loaded_visit_id or _carrier(planned, extra)
        if target is not None and target in out:
            got = line(target, extra.product_id)
            got.add(extra.quantity, "missing", extra.note)
            got.missing_ids.append(extra.id)
    for ld in loads:
        line(ld.visit_id, ld.product_id).load = ld
    returned = db.execute(
        select(CrmStockMove.visit_id, CrmStockMove.product_id, func.sum(CrmStockMove.quantity))
        .where(CrmStockMove.kind == "returned", CrmStockMove.visit_id.in_(visit_ids))
        .group_by(CrmStockMove.visit_id, CrmStockMove.product_id)
    )
    for back_visit, back_product, total in returned:
        if back_visit in out and back_product in out[back_visit]:
            out[back_visit][back_product].returned = Decimal(total)
    for lines in out.values():
        for got in lines.values():
            if got.load is not None and not got.sources:
                got.quantity = got.load.quantity  # no longer asked: what was loaded
    return {
        visit_id: sorted(
            lines.values(),
            key=lambda ln: (
                ln.product.kind != "equipment",
                storage_key(ln.product.storage),
                ln.product.name.lower(),
            ),
        )
        for visit_id, lines in out.items()
    }


def _planned(db: Session, owners: set[Owner], today: date) -> dict[Owner, list[uuid.UUID]]:
    """The planned visits from today of each contract or work, in order."""
    if not owners:
        return {}
    rows = db.scalars(
        select(CrmVisit)
        .where(
            CrmVisit.status == "planned",
            CrmVisit.day >= today,
            _owner_filter(CrmVisit.contract_id, CrmVisit.project_id, owners),
        )
        .order_by(CrmVisit.day, CrmVisit.start_time, CrmVisit.created_at, CrmVisit.id)
    )
    found: dict[Owner, list[uuid.UUID]] = {}
    for visit in rows:
        if (owner := owner_of(visit)) is not None:
            found.setdefault(owner, []).append(visit.id)
    return found


def _carrier(planned: dict[Owner, list[uuid.UUID]], extra: CrmPickExtra) -> uuid.UUID | None:
    """The visit that brings an open missing: the first planned one after the visit it was
    reported from (never that one: the agent is still there)."""
    ids = planned.get(_row_owner(extra.contract_id, extra.project_id), [])
    if extra.reported_visit_id in ids:
        ids = ids[ids.index(extra.reported_visit_id) + 1 :]
    return ids[0] if ids else None


def missing_without_visit(db: Session, today: date) -> list[CrmPickExtra]:
    """The open missing with no planned visit to bring them (the oldest first): « À traiter »
    names them."""
    extras = list(
        db.scalars(
            select(CrmPickExtra)
            .where(CrmPickExtra.kind == "missing", CrmPickExtra.loaded_visit_id.is_(None))
            .order_by(CrmPickExtra.created_at, CrmPickExtra.id)
        )
    )
    planned = _planned(db, {_row_owner(e.contract_id, e.project_id) for e in extras}, today)
    return [e for e in extras if _carrier(planned, e) is None]


def lines_of(db: Session, visit: CrmVisit, today: date) -> list[Line]:
    return visit_lines(db, [visit], today).get(visit.id, [])


def _who(db: Session, loads: Sequence[CrmPickLoad]) -> dict[uuid.UUID, str]:
    agent_ids = {ld.agent_id for ld in loads if ld.agent_id}
    user_ids = {ld.user_id for ld in loads if ld.user_id and not ld.agent_id}
    names: dict[uuid.UUID, str] = {}
    if agent_ids:
        names |= {
            a.id: a.name for a in db.scalars(select(CrmAgent).where(CrmAgent.id.in_(agent_ids)))
        }
    if user_ids:
        names |= {
            u.id: u.full_name or u.email
            for u in db.scalars(select(User).where(User.id.in_(user_ids)))
        }
    found: dict[uuid.UUID, str] = {}
    for ld in loads:
        who = ld.agent_id or ld.user_id
        found[ld.id] = names.get(who, "") if who is not None else ""
    return found


def picks_out(db: Session, lines: Sequence[Line]) -> list[VisitPickOut]:
    who = _who(db, [ln.load for ln in lines if ln.load is not None])
    return [
        VisitPickOut(
            product_id=ln.product.id,
            product_name=ln.product.name,
            unit=ln.product.unit,
            kind=ln.product.kind,
            storage=ln.product.storage,
            quantity=qty(ln.quantity),
            sources=ln.sources,
            added_ids=ln.added_ids,
            notes=ln.notes,
            loaded_qty=qty(ln.load.quantity) if ln.load is not None else None,
            loaded_by=(who.get(ln.load.id) or None) if ln.load is not None else None,
            returned_qty=qty(ln.returned),
        )
        for ln in lines
    ]


# ---------- loading, unloading, giving back -------------------------------------------------


def load(
    db: Session,
    visit: CrmVisit,
    product_id: uuid.UUID,
    today: date,
    *,
    user_id: uuid.UUID | None = None,
    agent_id: uuid.UUID | None = None,
) -> None:
    """« Chargé »: the line's quantity leaves the depot (a product only); no commit."""
    got = next((ln for ln in lines_of(db, visit, today) if ln.product.id == product_id), None)
    if got is None:
        raise ApiError(404, "no_line", "Rien à charger pour cet article sur ce passage.")
    if got.load is not None:
        return
    row = CrmPickLoad(
        org_id=visit.org_id,
        visit_id=visit.id,
        product_id=product_id,
        quantity=got.quantity,
        user_id=user_id,
        agent_id=agent_id,
    )
    try:
        with db.begin_nested():  # two clicks at once: the second finds it loaded
            db.add(row)
            db.flush()
    except IntegrityError:
        return
    if got.product.kind == "product":
        move(
            db,
            got.product,
            "loaded",
            -got.quantity,
            user_id=None if agent_id else user_id,
            agent_id=agent_id,
            visit_id=visit.id,
        )
    for extra_id in got.missing_ids:
        extra = db.get(CrmPickExtra, extra_id)
        if extra is not None and extra.loaded_visit_id is None:
            extra.loaded_visit_id = visit.id


def unload(db: Session, visit: CrmVisit, product_id: uuid.UUID) -> None:
    """Unticked: the load, its move and the returns are undone, the missing open again."""
    row = db.scalar(
        select(CrmPickLoad).where(
            CrmPickLoad.visit_id == visit.id, CrmPickLoad.product_id == product_id
        )
    )
    if row is None:
        return
    product = db.scalars(
        select(CrmProduct).where(CrmProduct.id == product_id).with_for_update()
    ).one()
    moves = list(
        db.scalars(
            select(CrmStockMove).where(
                CrmStockMove.visit_id == visit.id,
                CrmStockMove.product_id == product_id,
                CrmStockMove.kind.in_(("loaded", "returned")),
            )
        )
    )
    product.stock_qty = product.stock_qty - sum((m.quantity for m in moves), ZERO)
    for m in moves:
        db.delete(m)
    for extra in db.scalars(
        select(CrmPickExtra).where(
            CrmPickExtra.loaded_visit_id == visit.id, CrmPickExtra.product_id == product_id
        )
    ):
        extra.loaded_visit_id = None
    db.delete(row)
    db.flush()


def give_back(
    db: Session,
    visit: CrmVisit,
    product_id: uuid.UUID,
    quantity: Decimal,
    *,
    user_id: uuid.UUID | None = None,
    agent_id: uuid.UUID | None = None,
) -> None:
    """« Rapporté au dépôt »: part of a loaded product comes back (+); no commit."""
    row = db.scalar(
        select(CrmPickLoad).where(
            CrmPickLoad.visit_id == visit.id, CrmPickLoad.product_id == product_id
        )
    )
    product = db.get(CrmProduct, product_id)
    if row is None or product is None or product.kind != "product":
        raise ApiError(409, "not_loaded", "Seul un produit chargé se rapporte.")
    back = db.scalar(
        select(func.coalesce(func.sum(CrmStockMove.quantity), 0)).where(
            CrmStockMove.visit_id == visit.id,
            CrmStockMove.product_id == product_id,
            CrmStockMove.kind == "returned",
        )
    )
    left = row.quantity - Decimal(back or 0)
    if quantity > left:
        raise ApiError(422, "too_much", f"{qty(left)} au plus à rapporter.")
    move(
        db,
        product,
        "returned",
        quantity,
        user_id=None if agent_id else user_id,
        agent_id=agent_id,
        visit_id=visit.id,
    )


# ---------- the office: the lines of a visit ------------------------------------------------


def _visit(db: Session, visit_id: uuid.UUID) -> CrmVisit:
    from app.services.crm_visits import get_visit

    return get_visit(db, visit_id)


def _today() -> date:
    from app.services.crm_visits import today

    return today()


def _changeable(visit: CrmVisit, today: date) -> None:
    if visit.status == "cancelled":
        raise ApiError(409, "cancelled", "Ce passage est annulé.")
    if visit.day < today:
        raise ApiError(409, "past", "Ce passage est passé.")


def visit_picks(db: Session, visit_id: uuid.UUID) -> list[VisitPickOut]:
    visit = _visit(db, visit_id)
    return picks_out(db, lines_of(db, visit, _today()))


def add_extra(db: Session, user: User, visit_id: uuid.UUID, data: ExtraIn) -> list[VisitPickOut]:
    visit = _visit(db, visit_id)
    today = _today()
    _changeable(visit, today)
    product = db.get(CrmProduct, data.product_id)
    if product is None or product.archived_at is not None:
        raise ApiError(422, "unknown_product", "Produit inconnu.")
    count = db.scalar(
        select(func.count(CrmPickExtra.id)).where(
            CrmPickExtra.visit_id == visit.id, CrmPickExtra.kind == "added"
        )
    )
    if (count or 0) >= MAX_EXTRAS:
        raise ApiError(422, "extras_full", f"{MAX_EXTRAS} lignes ajoutées au plus par passage.")
    db.add(
        CrmPickExtra(
            org_id=visit.org_id,
            visit_id=visit.id,
            product_id=product.id,
            quantity=data.quantity,
            kind="added",
            note=data.note,
            user_id=user.id,
        )
    )
    db.commit()
    return picks_out(db, lines_of(db, visit, today))


def remove_extra(
    db: Session, user: User, visit_id: uuid.UUID, extra_id: uuid.UUID
) -> list[VisitPickOut]:
    visit = _visit(db, visit_id)
    today = _today()
    extra = db.get(CrmPickExtra, extra_id)
    if extra is None or extra.visit_id != visit.id or extra.kind != "added":
        raise ApiError(404, "not_found", "Ligne introuvable.")
    _changeable(visit, today)
    db.delete(extra)
    db.commit()
    return picks_out(db, lines_of(db, visit, today))


def office_load(
    db: Session, user: User, visit_id: uuid.UUID, product_id: uuid.UUID
) -> list[VisitPickOut]:
    visit = _visit(db, visit_id)
    today = _today()
    _changeable(visit, today)
    load(db, visit, product_id, today, user_id=user.id)
    db.commit()
    return picks_out(db, lines_of(db, visit, today))


def office_unload(
    db: Session, user: User, visit_id: uuid.UUID, product_id: uuid.UUID
) -> list[VisitPickOut]:
    visit = _visit(db, visit_id)
    today = _today()
    _changeable(visit, today)
    unload(db, visit, product_id)
    db.commit()
    return picks_out(db, lines_of(db, visit, today))


def office_give_back(
    db: Session, user: User, visit_id: uuid.UUID, product_id: uuid.UUID, quantity: Decimal
) -> list[VisitPickOut]:
    visit = _visit(db, visit_id)
    today = _today()
    if visit.day > today:
        raise ApiError(409, "future", "Ce passage n'a pas encore eu lieu.")
    give_back(db, visit, product_id, quantity, user_id=user.id)
    db.commit()
    return picks_out(db, lines_of(db, visit, today))


# ---------- the day's lists, the week's need -------------------------------------------------

WEEK = 7  # the need and the day selector: today and the six days after
NO_AGENT = "Sans agent"


def _day_visits(db: Session, day: date) -> list[CrmVisit]:
    return list(
        db.scalars(
            select(CrmVisit)
            .where(CrmVisit.day == day, CrmVisit.status != "cancelled")
            .order_by(CrmVisit.start_time, CrmVisit.created_at, CrmVisit.id)
        )
    )


def _agents_of(db: Session, visits: Sequence[CrmVisit]) -> dict[uuid.UUID, list[uuid.UUID]]:
    """The agents of each visit (none: an empty list)."""
    found: dict[uuid.UUID, list[uuid.UUID]] = {v.id: [] for v in visits}
    if visits:
        rows = db.execute(
            select(CrmVisitAgent.visit_id, CrmVisitAgent.agent_id).where(
                CrmVisitAgent.visit_id.in_(list(found))
            )
        )
        for visit_id, agent_id in rows:
            found[visit_id].append(agent_id)
    return found


def _list_out(
    agent_id: uuid.UUID | None,
    name: str,
    visits: Sequence[VisitOut],
    lines: dict[uuid.UUID, list[Line]],
) -> PickListOut:
    merged: dict[uuid.UUID, PickLineOut] = {}
    order: dict[uuid.UUID, tuple[bool, object, str]] = {}
    total: dict[uuid.UUID, Decimal] = {}
    for visit in visits:
        for ln in lines.get(visit.id, []):
            pid = ln.product.id
            if pid not in merged:
                merged[pid] = PickLineOut(
                    product_id=pid,
                    name=ln.product.name,
                    unit=ln.product.unit,
                    kind=ln.product.kind,
                    storage=ln.product.storage,
                    quantity="0",
                    loaded=True,
                    parts=[],
                    missing=False,
                )
                order[pid] = (
                    ln.product.kind != "equipment",
                    storage_key(ln.product.storage),
                    ln.product.name.lower(),
                )
                total[pid] = ZERO
            got = merged[pid]
            total[pid] += ln.quantity
            got.loaded = got.loaded and ln.load is not None
            got.missing = got.missing or "missing" in ln.sources
            got.parts.append(
                PickPartOut(
                    visit_id=visit.id,
                    client_name=visit.client_name,
                    start_time=visit.start_time,
                    quantity=qty(ln.quantity),
                )
            )
    for pid, got in merged.items():
        got.quantity = qty(total[pid])
    rows = sorted(merged.values(), key=lambda r: order[r.product_id])
    return PickListOut(
        agent_id=agent_id,
        agent_name=name,
        visits=[
            PickVisitOut(id=v.id, start_time=v.start_time, client_name=v.client_name, title=v.title)
            for v in visits
        ],
        lines=rows,
        loaded=sum(1 for r in rows if r.loaded),
        total=len(rows),
    )


def day_lists(
    db: Session, day: date, today: date, agent_id: uuid.UUID | None = None
) -> list[PickListOut]:
    """One list per agent of the day (by name), then « Sans agent »; lists without a line are
    left out. With ``agent_id``, that agent's list only."""
    from app.services.crm_visits import visits_out

    visits = _day_visits(db, day)
    if not visits:
        return []
    lines = visit_lines(db, visits, today)
    shown = {v.id: v for v in visits_out(db, visits, datetime.now(UTC))}
    agents = _agents_of(db, visits)
    names = {
        a.id: a.name
        for a in db.scalars(
            select(CrmAgent).where(CrmAgent.id.in_({a for ids in agents.values() for a in ids}))
        )
    }
    groups: list[tuple[uuid.UUID | None, str, list[VisitOut]]] = []
    for aid in sorted(names, key=lambda a: (names[a].lower(), str(a))):
        groups.append((aid, names[aid], [shown[v.id] for v in visits if aid in agents[v.id]]))
    groups.append((None, NO_AGENT, [shown[v.id] for v in visits if not agents[v.id]]))
    if agent_id is not None:
        groups = [g for g in groups if g[0] == agent_id]
    out = [_list_out(aid, name, owned, lines) for aid, name, owned in groups if owned]
    return [lst for lst in out if lst.lines]


def week_counts(
    db: Session, today: date, agent_id: uuid.UUID | None = None
) -> list[PickDayCountOut]:
    """For the seven days from today: how many lines are still to load."""
    end = today + timedelta(days=WEEK - 1)
    visits = list(
        db.scalars(
            select(CrmVisit).where(CrmVisit.status != "cancelled", CrmVisit.day.between(today, end))
        )
    )
    if agent_id is not None:
        mine = {vid for vid, ids in _agents_of(db, visits).items() if agent_id in ids}
        visits = [v for v in visits if v.id in mine]
    lines = visit_lines(db, visits, today)
    counts = {today + timedelta(days=i): 0 for i in range(WEEK)}
    for v in visits:
        counts[v.day] += sum(1 for ln in lines.get(v.id, []) if ln.load is None)
    return [PickDayCountOut(day=d, to_load=n) for d, n in counts.items()]


def needs(db: Session, today: date) -> dict[uuid.UUID, Decimal]:
    """The week's need of each article: the lines not loaded of the planned visits from today
    to six days after."""
    visits = list(
        db.scalars(
            select(CrmVisit).where(
                CrmVisit.status == "planned",
                CrmVisit.day.between(today, today + timedelta(days=WEEK - 1)),
            )
        )
    )
    found: dict[uuid.UUID, Decimal] = {}
    for lines in visit_lines(db, visits, today).values():
        for ln in lines:
            if ln.load is None:
                found[ln.product.id] = found.get(ln.product.id, ZERO) + ln.quantity
    return found


def day_out(db: Session, day: date, agent_id: uuid.UUID | None = None) -> PickDayOut:
    today = _today()
    return PickDayOut(
        day=day,
        week=week_counts(db, today, agent_id),
        lists=day_lists(db, day, today, agent_id),
    )


def day_load(
    db: Session, user: User, data: DayLoadIn, shown: uuid.UUID | None = None
) -> PickDayOut:
    """Ticks (or unticks) the article on every visit of the day of that agent (None: the visits
    without an agent); answers the day as the page shows it (``shown``: one agent)."""
    today = _today()
    if data.day < today:
        raise ApiError(409, "past", "Ce jour est passé.")
    visits = visits_of_agent(db, data.day, data.agent_id)
    tick(db, visits, data.product_id, data.loaded, today, user_id=user.id)
    db.commit()
    return day_out(db, data.day, shown)


def visits_of_agent(db: Session, day: date, agent_id: uuid.UUID | None) -> list[CrmVisit]:
    """The day's visits of an agent (None: the visits without an agent), not cancelled."""
    visits = _day_visits(db, day)
    agents = _agents_of(db, visits)
    if agent_id is None:
        return [v for v in visits if not agents[v.id]]
    return [v for v in visits if agent_id in agents[v.id]]


def tick(
    db: Session,
    visits: Sequence[CrmVisit],
    product_id: uuid.UUID,
    loaded: bool,
    today: date,
    *,
    user_id: uuid.UUID | None = None,
    agent_id: uuid.UUID | None = None,
) -> None:
    """Loads (or unloads) the article on each of these visits that has it; no commit."""
    lines = visit_lines(db, visits, today)
    for visit in visits:
        if not any(ln.product.id == product_id for ln in lines.get(visit.id, [])):
            continue
        if loaded:
            load(db, visit, product_id, today, user_id=user_id, agent_id=agent_id)
        else:
            unload(db, visit, product_id)
