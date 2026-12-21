"""« Mes cadences » and what the « Prix » tab shows of the estimated hours (ADR-062).

Nothing here writes into a price sheet: see ``services.surfaces`` for the reading, the
corrections and « Reprendre toutes les heures ».
"""

import uuid
from dataclasses import dataclass
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import ApiError
from app.db.models import (
    AuditLog,
    Bid,
    DceFile,
    DceVersion,
    PriceSheet,
    ProductivityRate,
    SurfaceRead,
    User,
)
from app.domain.pricing import PriceLine
from app.domain.surface_hours import line_refs, plain, same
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


# ---------- the documents, the lines and the zones of a dossier ------------------------------

# the documents that may hold surfaces, in the order they are read; the RC, the CCAP and the
# acte d'engagement speak of other surfaces (the building, the insurance)
SURFACE_KINDS = ("cctp", "annex", "other", "dpgf", "dqe", "bpu")


def read_of(db: Session, bid_id: uuid.UUID) -> SurfaceRead | None:
    return db.scalar(select(SurfaceRead).where(SurfaceRead.bid_id == bid_id))


def surface_files(db: Session, bid: Bid) -> list[DceFile]:
    version = db.scalars(
        select(DceVersion)
        .where(DceVersion.bid_id == bid.id, DceVersion.status == "ready")
        .order_by(DceVersion.version.desc())
    ).first()
    if version is None:
        return []
    files = db.scalars(
        select(DceFile).where(
            DceFile.dce_version_id == version.id, DceFile.detected_kind.in_(SURFACE_KINDS)
        )
    )
    return sorted(files, key=lambda f: (SURFACE_KINDS.index(f.detected_kind), f.path))


@dataclass(frozen=True)
class LineRef:
    """A price line that zones can be tied to, the same in the twin files of the dossier."""

    ref: str
    section: str
    label: str
    unit: str


def ready_sheets(db: Session, bid: Bid, lock: bool = False) -> list[PriceSheet]:
    query = (
        select(PriceSheet)
        .join(DceFile, DceFile.id == PriceSheet.dce_file_id)
        .where(PriceSheet.bid_id == bid.id, PriceSheet.status == "ready")
        .order_by(DceFile.path)
    )
    return list(db.scalars(query.with_for_update(of=PriceSheet) if lock else query))


def lines_to_estimate(db: Session, bid: Bid) -> list[LineRef]:
    """The lines of the price files read, without the prices per hour and the rubriques set
    aside."""
    found: dict[str, LineRef] = {}
    for sheet in ready_sheets(db, bid):
        lines = [PriceLine.from_dict(d) for d in sheet.lines]
        refs = line_refs(lines)
        for ln in lines:
            if not ln.hourly and ln.section not in (sheet.excluded_sections or []):
                found.setdefault(refs[ln.id], LineRef(refs[ln.id], ln.section, ln.label, ln.unit))
    return list(found.values())
