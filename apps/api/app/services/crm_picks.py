"""The lists « à emporter » (ADR-061): each contract or work has a list (with a rhythm per
line), each visit gets its lines from it, the agent loads them at the depot."""

import uuid

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.core.errors import ApiError
from app.db.models import AuditLog, CrmPickItem, CrmProduct, User
from app.schemas.crm_logistics import PickItemOut, PickItemsIn
from app.services.crm_contracts import get_contract
from app.services.crm_projects import get_project
from app.services.crm_stock import qty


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
