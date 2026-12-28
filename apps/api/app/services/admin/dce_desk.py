"""The Windows program « Pilao DCE » (ADR-105): the person types the captcha, the program takes the
files and sends them to « Tous les DCE ».

Its key belongs to one administrator and opens these routes only (``routers/dce_desk.py``): the
notices to take by hand and the deposit of their files, never a company, a setting or an account.
"""

import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.security import hash_token, new_token
from app.db.models import PlatformAdmin
from app.domain.dce_library import TRADES, Trade
from app.schemas.dce_desk import (
    DeskDceOut,
    DeskKeyOut,
    DeskListOut,
    DeskNoticeOut,
    DeskRefusalOut,
    DeskTradeOut,
)
from app.services.admin import audit, dce_library

PREFIX = "pilao_dce_"  # recognised at sight, by the person and by the program
USE_KEPT = timedelta(minutes=1)  # the last use, not every request


# ---------- the key -------------------------------------------------------------------------


def state(admin: PlatformAdmin) -> DeskKeyOut:
    return DeskKeyOut(created_at=admin.desk_key_created_at, used_at=admin.desk_key_used_at)


def new_key(db: Session, admin: PlatformAdmin, ip: str | None) -> str:
    """Shown once; the one before stops at once."""
    key = PREFIX + new_token()
    admin.desk_key_hash = hash_token(key)
    admin.desk_key_created_at, admin.desk_key_used_at = datetime.now(UTC), None
    audit.record(db, "dce_desk_key_created", admin=admin, ip=ip)
    db.commit()
    return key


def close_key(db: Session, admin: PlatformAdmin, ip: str | None) -> None:
    if admin.desk_key_hash is None:
        return
    admin.desk_key_hash = admin.desk_key_created_at = admin.desk_key_used_at = None
    audit.record(db, "dce_desk_key_closed", admin=admin, ip=ip)
    db.commit()


def who(db: Session, key: str) -> PlatformAdmin | None:
    """The administrator behind a key, if it still opens."""
    if not key.startswith(PREFIX):
        return None
    admin = db.scalar(
        select(PlatformAdmin).where(
            PlatformAdmin.desk_key_hash == hash_token(key), PlatformAdmin.disabled_at.is_(None)
        )
    )
    if admin is None:
        return None
    now = datetime.now(UTC)
    if admin.desk_key_used_at is None or admin.desk_key_used_at < now - USE_KEPT:
        admin.desk_key_used_at = now
        db.commit()
    return admin


# ---------- what the program is given -------------------------------------------------------


def to_take(db: Session, trade: Trade, days: int, now: datetime) -> DeskListOut:
    """The list « À prendre à la main », whole and in its order (ADR-064)."""
    found = dce_library.open_notices(db, {trade}, now, days)
    notices = []
    for n in found:
        if n.state != "manual":
            continue
        row = dce_library.shown(n)
        notices.append(
            DeskNoticeOut(
                platform=n.src.platform if n.src else "other",
                home_only=n.src is None or n.src.home_only,
                id=row.id,
                title=row.title,
                buyer_name=row.buyer_name,
                reference=row.reference,
                deadline_at=row.deadline_at,
                site=row.site,
                page_url=row.page_url,
                notice_url=row.notice_url,
                guide=row.guide,
                rank=row.rank,
            )
        )
    trades = [DeskTradeOut(trade=t, label=dce_library.TRADE_LABELS[t]) for t in TRADES]
    return DeskListOut(trade=trade, trades=trades, notices=notices)


def standing(db: Session, tender_id: uuid.UUID, now: datetime) -> DeskDceOut:
    there = dce_library.contents(db, tender_id, now)
    return DeskDceOut(
        status=there.status,
        checking=sum(1 for u in there.uploads if u.status == "checking"),
        files=[f.path for f in there.files],
        refused=[
            DeskRefusalOut(id=u.id, name=u.filename, reason=u.error or "")
            for u in there.uploads
            if u.status == "error"
        ],
    )
