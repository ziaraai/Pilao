"""The key of the Windows program « Pilao DCE » (ADR-105), created and closed on « Tous les DCE »."""

from fastapi import APIRouter, Request, Response

from app.core.admin_deps import AdminDb, CurrentAdmin
from app.core.net import client_ip
from app.schemas.dce_desk import DeskKeyOut, DeskNewKeyOut
from app.services.admin import dce_desk as svc

router = APIRouter(prefix="/admin/dce-desk-key", tags=["admin"])


@router.get("")
def key_state(ctx: CurrentAdmin) -> DeskKeyOut:
    return svc.state(ctx.admin)


@router.post("", status_code=201)
def create_key(request: Request, ctx: CurrentAdmin, db: AdminDb) -> DeskNewKeyOut:
    """Shown once. It replaces the one before, which stops at once."""
    return DeskNewKeyOut(key=svc.new_key(db, ctx.admin, client_ip(request)))


@router.delete("", status_code=204)
def close_key(request: Request, ctx: CurrentAdmin, db: AdminDb) -> Response:
    svc.close_key(db, ctx.admin, client_ip(request))
    return Response(status_code=204)
