"""The public page of the requests (ADR-095): no account, a request's address is its key."""

from typing import Annotated, BinaryIO

from fastapi import APIRouter, Depends, Form, Path, Query, Request, Response, UploadFile
from sqlalchemy.orm import Session

from app.core.email import Mailer, get_mailer
from app.core.net import client_ip
from app.core.ratelimit import SlidingWindowLimiter
from app.db.session import get_db
from app.domain import towns
from app.domain.trades import TRADES
from app.routers.files import Storage, _scanner
from app.schemas.client_request import (
    AccessOut,
    CodeIn,
    DraftIn,
    PrioritiesIn,
    RequestCreatedOut,
    RequestOut,
    TownOut,
    TradeOut,
)
from app.schemas.quote_page import _plain
from app.services.requests import access, closing, intake
from app.storage.antivirus import VirusScanner
from app.workers.queue import JobQueue, get_job_queue

router = APIRouter(prefix="/client-requests", tags=["client-requests"])
Db = Annotated[Session, Depends(get_db)]  # unscoped: a request belongs to no company
Queue = Annotated[JobQueue, Depends(get_job_queue)]
Mail = Annotated[Mailer, Depends(get_mailer)]
Token = Annotated[str, Path(max_length=100)]
_reads = SlidingWindowLimiter(max_calls=300, window_seconds=60)  # for one address
_writes = SlidingWindowLimiter(max_calls=30, window_seconds=300)
_starts = SlidingWindowLimiter(intake.PER_ADDRESS, intake.PER_ADDRESS_SECONDS)


def _who(request: Request) -> str:
    return client_ip(request) or "unknown"


def _private(response: Response) -> None:
    response.headers.update({"Cache-Control": "private, no-store", "X-Robots-Tag": "noindex"})


def _read(request: Request) -> None:
    _reads.check(_who(request))


def _write(request: Request) -> None:
    _writes.check(_who(request))


READ = [Depends(_private), Depends(_read)]
WRITE = [Depends(_private), Depends(_write)]


@router.get("/access", dependencies=READ)
def who_can_ask(trial: Annotated[str | None, Query(max_length=100)] = None) -> AccessOut:
    return AccessOut(
        open=access.is_open(trial),
        individuals=access.is_trial(trial) or access.individuals_too(),
        trades=[TradeOut(code=t.code, label=t.label) for t in TRADES.values()],
    )


@router.get("/towns", dependencies=READ)
def find_towns(q: Annotated[str, Query(max_length=100)]) -> list[TownOut]:
    return [TownOut(postal_code=t.postal_code, name=t.name) for t in towns.search(q)]


@router.post("", status_code=201, dependencies=WRITE)
def write(
    request: Request,
    db: Db,
    storage: Storage,
    queue: Queue,
    scanner: Annotated[VirusScanner, Depends(_scanner)],
    text: Annotated[str, Form(max_length=20_000)],
    trial: Annotated[str | None, Form(max_length=100)] = None,
    files: list[UploadFile] | None = None,
) -> RequestCreatedOut:
    _starts.check(_who(request))
    deposited: list[tuple[BinaryIO, str | None]] = [(f.file, f.filename) for f in files or []]
    said = str(_plain(text)).strip()
    return RequestCreatedOut(
        token=intake.start(db, said, deposited, trial, storage, scanner, queue)
    )


@router.get("/{token}", dependencies=READ)
def page(token: Token, db: Db) -> RequestOut:
    return intake.shown(db, intake.by_token(db, token))


@router.post("/{token}/code", dependencies=WRITE)
def send_code(token: Token, data: DraftIn, db: Db, mailer: Mail) -> RequestOut:
    """What the client corrected, kept; six digits go to their e-mail."""
    return intake.send_code(db, token, data, mailer)


@router.put("/{token}/priorities", dependencies=WRITE)
def change_priorities(token: Token, data: PrioritiesIn, db: Db) -> RequestOut:
    """What matters most, changed once the quotes are there: their order follows."""
    request = intake.by_token(db, token, hold=True)
    request.priorities = list(data.priorities)
    db.commit()
    return intake.shown(db, request)


@router.post("/{token}/stop", dependencies=WRITE)
def stop(token: Token, db: Db, queue: Queue) -> RequestOut:
    """« Arrêter ma demande »: no more quotes, the companies that answered are told."""
    request = intake.by_token(db, token, hold=True)
    closing.stop(request, "client")
    db.commit()
    intake.follow(queue, request.id)
    return intake.shown(db, request)


@router.delete("/{token}", status_code=204, dependencies=WRITE)
def erase(token: Token, db: Db, storage: Storage, queue: Queue) -> Response:
    """« Effacer ma demande »: everything the client gave, at once."""
    request = intake.by_token(db, token, hold=True)
    request_id, sent = request.id, request.opened_at is not None
    closing.erase(db, request, storage)
    if sent:
        intake.follow(queue, request_id)
    return Response(status_code=204)


@router.post("/{token}/confirm", dependencies=WRITE)
def confirm(token: Token, data: CodeIn, db: Db, mailer: Mail, queue: Queue) -> RequestOut:
    return intake.confirm(db, token, data.code, mailer, queue)
