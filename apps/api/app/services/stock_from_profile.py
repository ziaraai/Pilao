"""The stock opened after the profile (US-1.8, ADR-099): it takes the machines and the products
already written there, so that nothing is typed twice. The article is then the source."""

import uuid
from collections.abc import Sequence
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import ApiError
from app.db.models import CompanyProduct, CrmProduct, Equipment, Organization, User
from app.domain.company_sources import same_thing
from app.schemas.profile import ProfileLineOut
from app.services import crm_stock
from app.services.profile import audit
from app.services.profile_sources import GONE, Line, complete, copy, lines

UNIT = "u"


def profile_lines(db: Session) -> list[ProfileLineOut]:
    """The machines and the products of the profile the stock does not have."""
    return [
        ProfileLineOut(
            id=line.id,
            kind="equipment" if isinstance(line, Equipment) else "product",
            name=line.name,
            detail=" ".join(filter(None, (line.brand, line.model))) or None,
        )
        for line in lines(db)
        if line.crm_product_id is None
    ]


def take_lines(
    db: Session, org: Organization, user: User, ids: Sequence[uuid.UUID]
) -> list[ProfileLineOut]:
    """The stock takes these lines; an article of the same name is linked, never doubled."""
    linked = {line.crm_product_id for line in lines(db)}
    articles = {
        (p.kind, same_thing(p.name)): p
        for p in db.scalars(select(CrmProduct).where(CrmProduct.archived_at.is_(None)))
        if p.id not in linked
    }
    for line_id in dict.fromkeys(ids):
        line: Line | None = db.get(Equipment, line_id) or db.get(CompanyProduct, line_id)
        if line is None:
            raise ApiError(404, "not_found", GONE)
        if line.crm_product_id is not None:
            continue
        kind = "equipment" if isinstance(line, Equipment) else "product"
        product = articles.pop((kind, same_thing(line.name)), None)
        held = line.quantity if isinstance(line, Equipment) else None
        if product is None:
            product = CrmProduct(org_id=org.id, kind=kind, name=line.name, unit=UNIT)
            db.add(product)
            db.flush()
            audit(db, user.id, "create", "crm_product", product.id, {"name": product.name})
            if held:  # the first count: a move, like every change of the stock
                crm_stock.move(db, product, "count", Decimal(held), user_id=user.id)
        complete(product, line)
        copy(line, product)
        db.flush()
    db.commit()
    return profile_lines(db)
