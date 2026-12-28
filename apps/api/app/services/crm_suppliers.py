"""The suppliers of a company (ADR-061): who the depot orders from. Archived, never deleted,
since their orders keep them."""

import uuid
from datetime import UTC, datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.errors import ApiError
from app.db.models import AuditLog, CrmOrder, CrmSupplier, User
from app.schemas.crm_logistics import SupplierIn, SupplierOut

MAX_SUPPLIERS = 200
SUPPLIER_NOT_FOUND = "Fournisseur introuvable."


def get_supplier(db: Session, supplier_id: uuid.UUID) -> CrmSupplier:
    supplier = db.get(CrmSupplier, supplier_id)  # the session is scoped
    if supplier is None:
        raise ApiError(404, "not_found", SUPPLIER_NOT_FOUND)
    return supplier


def usable_supplier(db: Session, supplier_id: uuid.UUID) -> CrmSupplier:
    """A supplier of this company, not archived (an order goes only to such a one)."""
    supplier = db.get(CrmSupplier, supplier_id)
    if supplier is None or supplier.archived_at is not None:
        raise ApiError(422, "unknown_supplier", "Fournisseur inconnu.")
    return supplier


def _out(supplier: CrmSupplier, orders: int) -> SupplierOut:
    return SupplierOut(
        id=supplier.id,
        name=supplier.name,
        contact_name=supplier.contact_name,
        email=supplier.email,
        phone=supplier.phone,
        delay_days=supplier.delay_days,
        note=supplier.note,
        archived=supplier.archived_at is not None,
        orders=orders,
    )


def _orders(db: Session) -> dict[uuid.UUID, int]:
    rows = db.execute(
        select(CrmOrder.supplier_id, func.count(CrmOrder.id)).group_by(CrmOrder.supplier_id)
    )
    return {sid: n for sid, n in rows}


def _audit(db: Session, user: User, action: str, supplier: CrmSupplier) -> None:
    db.add(
        AuditLog(
            org_id=supplier.org_id,
            user_id=user.id,
            action=action,
            entity="crm_supplier",
            entity_id=supplier.id,
            meta={"name": supplier.name},
        )
    )


def list_suppliers(db: Session, archived: bool = False) -> list[SupplierOut]:
    query = select(CrmSupplier).order_by(func.lower(CrmSupplier.name), CrmSupplier.created_at)
    if archived:
        query = query.where(CrmSupplier.archived_at.is_not(None))
    else:
        query = query.where(CrmSupplier.archived_at.is_(None))
    counts = _orders(db)
    return [_out(s, counts.get(s.id, 0)) for s in db.scalars(query)]


def one_supplier(db: Session, supplier: CrmSupplier) -> SupplierOut:
    return _out(supplier, _orders(db).get(supplier.id, 0))


def _room_for_one_more(db: Session) -> None:
    count = (
        db.scalar(select(func.count(CrmSupplier.id)).where(CrmSupplier.archived_at.is_(None))) or 0
    )
    if count >= MAX_SUPPLIERS:
        raise ApiError(422, "suppliers_full", f"{MAX_SUPPLIERS} fournisseurs au plus.")


def create_supplier(db: Session, user: User, data: SupplierIn) -> SupplierOut:
    _room_for_one_more(db)
    supplier = CrmSupplier(org_id=user.org_id, **data.model_dump())
    db.add(supplier)
    db.flush()
    _audit(db, user, "create", supplier)
    db.commit()
    return one_supplier(db, supplier)


def update_supplier(
    db: Session, user: User, supplier_id: uuid.UUID, data: SupplierIn
) -> SupplierOut:
    supplier = get_supplier(db, supplier_id)
    for key, value in data.model_dump().items():
        setattr(supplier, key, value)
    _audit(db, user, "update", supplier)
    db.commit()
    return one_supplier(db, supplier)


def archive_supplier(db: Session, user: User, supplier_id: uuid.UUID) -> None:
    supplier = get_supplier(db, supplier_id)
    supplier.archived_at = supplier.archived_at or datetime.now(UTC)
    _audit(db, user, "archive", supplier)
    db.commit()


def restore_supplier(db: Session, user: User, supplier_id: uuid.UUID) -> SupplierOut:
    supplier = get_supplier(db, supplier_id)
    if supplier.archived_at is not None:
        _room_for_one_more(db)
        supplier.archived_at = None
        _audit(db, user, "restore", supplier)
        db.commit()
    return one_supplier(db, supplier)
