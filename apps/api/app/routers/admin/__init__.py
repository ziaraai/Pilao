"""Routes of the platform administration, all under ``/admin`` (ADR-040)."""

from fastapi import APIRouter

from app.routers.admin import (
    accounts,
    auth,
    dce_desk,
    dce_library,
    notifications,
    plans,
    requests,
    settings,
    supervision,
)

router = APIRouter()
router.include_router(auth.router)
router.include_router(supervision.router)
router.include_router(accounts.router)
router.include_router(plans.router)
router.include_router(settings.router)
router.include_router(dce_library.router)
router.include_router(dce_desk.router)
router.include_router(notifications.router)
router.include_router(requests.router)
