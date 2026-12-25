"""« Envoi des e-mails »: the mailbox the company's documents leave by (ADR-091)."""

from typing import Annotated

from fastapi import APIRouter, Depends, Response

from app.core.deps import CurrentAuth, ScopedDb, require_admin
from app.db.models import User
from app.integrations.mx import MxLookup, get_mx_lookup
from app.schemas.mailbox import (
    MailboxGuessIn,
    MailboxGuessOut,
    MailboxIn,
    MailboxOut,
    MailboxTestOut,
)
from app.services import mailbox as svc

router = APIRouter(prefix="/mailbox", tags=["mailbox"])
Admin = Annotated[User, Depends(require_admin)]
Lookup = Annotated[MxLookup, Depends(get_mx_lookup)]


@router.get("")
def get_mailbox(ctx: CurrentAuth, db: ScopedDb) -> MailboxOut:
    return svc.out(db, ctx.user, ctx.org)


@router.post("/guess")
def guess_server(data: MailboxGuessIn, _: Admin, lookup: Lookup) -> MailboxGuessOut:
    """The mail server of an address, known from its provider."""
    return svc.guess(str(data.address), lookup)


@router.put("")
def put_mailbox(data: MailboxIn, admin: Admin, ctx: CurrentAuth, db: ScopedDb) -> MailboxOut:
    """Tried with a real e-mail to the person who sets it, then kept."""
    return svc.save(db, admin, ctx.org, data)


@router.post("/test")
def try_mailbox(admin: Admin, ctx: CurrentAuth, db: ScopedDb) -> MailboxTestOut:
    return svc.try_again(db, admin, ctx.org)


@router.delete("", status_code=204)
def delete_mailbox(admin: Admin, ctx: CurrentAuth, db: ScopedDb) -> Response:
    svc.remove(db, admin, ctx.org)
    return Response(status_code=204)
