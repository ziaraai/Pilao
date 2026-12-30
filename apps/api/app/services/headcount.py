"""The company's total headcount and its look-alike team lines (US-1.10, ADR-107)."""

import uuid
from collections.abc import Collection

from sqlalchemy.orm import Session

from app.core.errors import ApiError
from app.db.models import HumanResource, Organization, User
from app.domain.headcount import Team, TeamLine, alike, kept, notice, range_text
from app.schemas.profile import HeadcountOut, TeamLineOut
from app.services.company_data import staff
from app.services.profile import audit, delete_item

STALE = "Ces lignes ont changé. Rechargez la page."


def _line(row: HumanResource) -> TeamLine:
    return TeamLine(
        str(row.id), row.qualification, row.count, row.origin is not None, row.counted_apart
    )


def team_of(db: Session, org: Organization) -> Team:
    return Team([_line(row) for row in staff(db)], org.headcount, org.headcount_range)


def shown(db: Session, org: Organization) -> HeadcountOut:
    team = team_of(db, org)
    groups = [(group, {line.key for line in kept(group)}) for group in alike(team.lines)]
    return HeadcountOut(
        total=team.total,
        counted=team.counted,
        official_range=range_text(team.code),
        notice=notice(team),
        alike=[
            [
                TeamLineOut(
                    id=uuid.UUID(line.key), name=line.name, count=line.count, kept=line.key in stay
                )
                for line in group
            ]
            for group, stay in groups
        ],
    )


def keep_total(db: Session, org: Organization, user: User, total: int | None) -> None:
    """Said by the company, never worked out by Pilao."""
    org.headcount = total
    audit(db, user.id, "set_headcount", "organization", org.id, {"total": total})


def set_total(db: Session, org: Organization, user: User, total: int | None) -> HeadcountOut:
    keep_total(db, org, user, total)
    db.commit()
    return shown(db, org)


def _group(db: Session, org: Organization, ids: Collection[uuid.UUID]) -> list[TeamLine]:
    """The group as the person saw it: another click or another line since, and it is not."""
    wanted = {str(i) for i in ids}
    for group in alike(team_of(db, org).lines):
        if {line.key for line in group} == wanted:
            return group
    raise ApiError(409, "stale", STALE)


def same_people(
    db: Session, org: Organization, user: User, ids: Collection[uuid.UUID]
) -> HeadcountOut:
    """One line stays (those of the CRM, else the largest); it takes what only the others say."""
    group = _group(db, org, ids)
    stay = {line.key for line in kept(group)}
    rows = [db.get_one(HumanResource, uuid.UUID(line.key)) for line in group]
    left = [row for row in rows if str(row.id) in stay]
    gone = [row for row in rows if str(row.id) not in stay]
    if left[0].origin is None:
        for row in gone:
            left[0].status = left[0].status or row.status
            left[0].description = left[0].description or row.description
    for row in gone:
        delete_item(db, org, user, row)
    return shown(db, org)


def other_people(
    db: Session, org: Organization, user: User, ids: Collection[uuid.UUID]
) -> HeadcountOut:
    for line in _group(db, org, ids):
        row = db.get_one(HumanResource, uuid.UUID(line.key))
        row.counted_apart = True
        audit(db, user.id, "count_apart", "human_resource", row.id)
    db.commit()
    return shown(db, org)
