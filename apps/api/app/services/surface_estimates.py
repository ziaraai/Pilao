"""« Mes cadences » and what the « Prix » tab shows of the estimated hours (ADR-062).

Nothing here writes into a price sheet: see ``services.surfaces`` for the reading, the
corrections and « Reprendre toutes les heures ».
"""

import uuid
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import ApiError
from app.db.models import AuditLog, ProductivityRate, User
from app.domain.surface_hours import plain, same
from app.schemas.surfaces import CadenceOut, CadencesIn
from app.services import credits

MAX_CADENCES = 60
CADENCES_FULL = "Votre liste de cadences est pleine (60) : retirez-en une dans le Profil."


def cadences_of(db: Session, org_id: uuid.UUID) -> list[ProductivityRate]:
    return list(
        db.scalars(
            select(ProductivityRate)
            .where(ProductivityRate.org_id == org_id)
            .order_by(ProductivityRate.position, ProductivityRate.created_at)
        )
    )


def cadences_out(db: Session, org_id: uuid.UUID) -> list[CadenceOut]:
    return [
        CadenceOut(name=c.name, m2_per_hour=plain(c.m2_per_hour)) for c in cadences_of(db, org_id)
    ]


def cadence_map(db: Session, org_id: uuid.UUID) -> dict[str, Decimal]:
    return {same(c.name): c.m2_per_hour for c in cadences_of(db, org_id)}


def _one_name_once(data: CadencesIn) -> None:
    seen: dict[str, str] = {}
    for item in data.cadences:
        name = item.cleaned()
        if same(name) in seen:
            raise ApiError(
                422,
                "duplicate_cadence",
                f"« {seen[same(name)]} » est deux fois dans la liste : gardez une seule cadence.",
            )
        seen[same(name)] = name


def _audit(db: Session, user: User, data: CadencesIn) -> None:
    db.add(
        AuditLog(
            user_id=user.id,
            action="update",
            entity="productivity_rates",
            meta={"count": len(data.cadences)},
        )
    )


def save_cadences(db: Session, user: User, org_id: uuid.UUID, data: CadencesIn) -> list[CadenceOut]:
    """The whole list is replaced: what the screen shows is what is saved."""
    _one_name_once(data)
    credits.lock_org(db, org_id)  # two savings at once: one after the other
    for row in cadences_of(db, org_id):
        db.delete(row)
    db.flush()
    for position, item in enumerate(data.cadences):
        db.add(
            ProductivityRate(
                org_id=org_id,
                name=item.cleaned(),
                m2_per_hour=item.m2_per_hour,
                position=position,
            )
        )
    _audit(db, user, data)
    db.commit()
    return cadences_out(db, org_id)


def add_cadences(db: Session, user: User, org_id: uuid.UUID, data: CadencesIn) -> list[CadenceOut]:
    """A few cadences typed in a dossier: a known name takes the new figure, the others join
    the end of the list."""
    _one_name_once(data)
    credits.lock_org(db, org_id)
    rows = cadences_of(db, org_id)
    known = {same(r.name): r for r in rows}
    fresh = [i for i in data.cadences if same(i.cleaned()) not in known]
    if len(rows) + len(fresh) > MAX_CADENCES:
        raise ApiError(422, "cadences_full", CADENCES_FULL)
    for item in data.cadences:
        row = known.get(same(item.cleaned()))
        if row is not None:
            row.m2_per_hour = item.m2_per_hour
    last = max((r.position for r in rows), default=-1)
    for offset, item in enumerate(fresh, start=1):
        db.add(
            ProductivityRate(
                org_id=org_id,
                name=item.cleaned(),
                m2_per_hour=item.m2_per_hour,
                position=last + offset,
            )
        )
    _audit(db, user, data)
    db.commit()
    return cadences_out(db, org_id)
