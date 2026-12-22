"""The administration's bell (ADR-064): the DCE a client waits for. Nothing is stored: a line
leaves by itself when the DCE is there, or when the notice is set aside."""

from datetime import datetime

from sqlalchemy.orm import Session

from app.domain.dce_library import TRADES
from app.schemas.admin import AdminNotificationOut, AdminNotificationsOut
from app.services.admin.dce_library import open_notices

MAX_ITEMS = 50


def notifications(db: Session, now: datetime) -> AdminNotificationsOut:
    waiting = [
        n
        for n in open_notices(db, set(TRADES), now, None, awaited=True)
        if n.rank == "urgent" and n.state in ("manual", "robot")
    ]
    return AdminNotificationsOut(
        count=len(waiting),
        items=[
            AdminNotificationOut(
                id=n.tender.id,
                title=n.tender.title,
                buyer_name=n.tender.buyer_name,
                deadline_at=n.tender.deadline_at,
                trade=n.trade,
                dossiers=n.interest.dossiers,
                since=n.interest.since or now,
                robot=n.state == "robot",
            )
            for n in waiting[:MAX_ITEMS]
        ],
    )
