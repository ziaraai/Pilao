"""What the companies do with the notices, in numbers (ADR-064): which DCE to work first.

The administration sees how many dossiers and companies, never which company works on which
notice. A company that set the notice aside, or that is suspended, does not count."""

import uuid
from datetime import datetime

from sqlalchemy import and_, case, func, or_, select
from sqlalchemy.orm import Session

from app.db.models import CompanyProfile, Organization, Tender, TenderMatch
from app.domain.dce_library import Interest
from app.services.alerts import DEFAULT_THRESHOLD
from app.services.dce_share import main_notice, waiting


def interests(db: Session, now: datetime) -> dict[uuid.UUID, Interest]:
    """By main notice, the ones somebody cares for only."""
    dossiers = waiting().subquery()
    main_id, since = dossiers.c[1], dossiers.c[2]
    asked = {
        main: (count, oldest, newest)
        for main, count, oldest, newest in db.execute(
            select(main_id, func.count(), func.min(since), func.max(since)).group_by(main_id)
        )
    }
    opened = or_(TenderMatch.viewed_at.is_not(None), TenderMatch.status == "tracked")
    good = TenderMatch.score >= func.coalesce(CompanyProfile.min_score_alert, DEFAULT_THRESHOLD)
    main = main_notice()
    seen = {
        found: (viewers, proposed)
        for found, viewers, proposed in db.execute(
            select(
                main,
                func.count(func.distinct(case((opened, TenderMatch.org_id)))),
                func.count(func.distinct(case((and_(~opened, good), TenderMatch.org_id)))),
            )
            .join(TenderMatch, TenderMatch.tender_id == Tender.id)
            .join(Organization, Organization.id == TenderMatch.org_id)
            .outerjoin(CompanyProfile, CompanyProfile.org_id == TenderMatch.org_id)
            .where(
                TenderMatch.status != "dismissed",
                Organization.suspended_at.is_(None),
                or_(Tender.deadline_at.is_(None), Tender.deadline_at > now),
            )
            .group_by(main)
        )
    }
    found = {}
    for notice in asked.keys() | seen.keys():
        count, oldest, newest = asked.get(notice, (0, None, None))
        viewers, proposed = seen.get(notice, (0, 0))
        found[notice] = Interest(count, viewers, proposed, oldest, newest)
    return found
