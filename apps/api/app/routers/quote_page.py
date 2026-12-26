"""The quote opened by its client (ADR-093): public routes, reached by the quote's link only."""

from typing import Annotated
from urllib.parse import quote as quoted

from fastapi import APIRouter, Depends, Path, Request, Response
from sqlalchemy.orm import Session

from app.core.net import client_ip
from app.core.ratelimit import SlidingWindowLimiter
from app.db.models import QuoteLink
from app.db.session import get_db
from app.schemas.quote_page import AcceptIn, AskIn, QuotePageOut, RefuseIn
from app.services import quote_page as svc
from app.storage.objects import ObjectStorage, get_storage
from app.workers.queue import JobQueue, get_job_queue

router = APIRouter(prefix="/quote-page", tags=["quote-page"])
Db = Annotated[Session, Depends(get_db)]  # unscoped until the token names the company
Storage = Annotated[ObjectStorage, Depends(get_storage)]
Queue = Annotated[JobQueue, Depends(get_job_queue)]
_reads = SlidingWindowLimiter(max_calls=300, window_seconds=60)  # for one address
_answers = SlidingWindowLimiter(max_calls=20, window_seconds=300)
_PRIVATE = {
    "Cache-Control": "private, no-store",
    "X-Robots-Tag": "noindex",
    "X-Content-Type-Options": "nosniff",
}


def _link(token: Annotated[str, Path(max_length=100)], request: Request, db: Db) -> QuoteLink:
    _reads.check(client_ip(request) or "unknown")
    return svc.link_by_token(db, token)


Link = Annotated[QuoteLink, Depends(_link)]


def _private(response: Response) -> None:
    response.headers.update(_PRIVATE)


def _slowly(request: Request) -> None:
    _answers.check(client_ip(request) or "unknown")


@router.get("/{token}", dependencies=[Depends(_private)])
def read(link: Link, db: Db, storage: Storage) -> QuotePageOut:
    return svc.page(db, link, storage)


@router.get("/{token}/pages/{number}", responses={200: {"content": {"image/webp": {}}}})
def picture(
    link: Link, db: Db, storage: Storage, number: Annotated[int, Path(ge=1, le=1000)]
) -> Response:
    """One page of the quote as a picture: the same on every phone."""
    return Response(
        svc.picture(db, link, number, storage), media_type="image/webp", headers=_PRIVATE
    )


@router.get("/{token}/pdf", responses={200: {"content": {"application/pdf": {}}}})
def document(link: Link, db: Db, storage: Storage) -> Response:
    """The quote's PDF; its signed copy once the client agreed."""
    name, data = svc.document(db, link, storage)
    disposition = f"attachment; filename=\"devis.pdf\"; filename*=UTF-8''{quoted(name)}"
    return Response(
        data,
        media_type="application/pdf",
        headers={**_PRIVATE, "Content-Disposition": disposition},
    )


@router.get("/{token}/logo", responses={200: {"content": {"image/png": {}}}})
def logo(link: Link, db: Db, storage: Storage) -> Response:
    data = svc.logo(db, link, storage)
    mime = "image/png" if data.startswith(b"\x89PNG") else "image/jpeg"
    return Response(data, media_type=mime, headers=_PRIVATE)


@router.post("/{token}/accept", dependencies=[Depends(_private), Depends(_slowly)])
def accept(
    data: AcceptIn, request: Request, link: Link, db: Db, storage: Storage, queue: Queue
) -> QuotePageOut:
    browser = request.headers.get("user-agent")
    return svc.accept(db, link, data, client_ip(request), browser, storage, queue)


@router.post("/{token}/refuse", dependencies=[Depends(_private), Depends(_slowly)])
def refuse(data: RefuseIn, link: Link, db: Db, storage: Storage, queue: Queue) -> QuotePageOut:
    return svc.refuse(db, link, data, storage, queue)


@router.post(
    "/{token}/questions", status_code=201, dependencies=[Depends(_private), Depends(_slowly)]
)
def ask(data: AskIn, link: Link, db: Db, storage: Storage, queue: Queue) -> QuotePageOut:
    return svc.ask(db, link, data, storage, queue)
