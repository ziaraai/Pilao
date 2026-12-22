"""The administration's bell (ADR-064): read every minute by its frame."""

from datetime import UTC, datetime

from fastapi import APIRouter

from app.core.admin_deps import AdminReadDb
from app.schemas.admin import AdminNotificationsOut
from app.services.admin import notifications as svc

router = APIRouter(prefix="/admin/notifications", tags=["admin"])


@router.get("")
def notifications(db: AdminReadDb) -> AdminNotificationsOut:
    return svc.notifications(db, datetime.now(UTC))
