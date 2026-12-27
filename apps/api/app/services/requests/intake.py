"""A client's request on the public page (ADR-095): written, corrected, sent once the e-mail is
theirs. No account: the page's address is the key."""

import hashlib
import hmac
import logging
import secrets
import uuid
from datetime import UTC, datetime, timedelta
from typing import BinaryIO

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.crypto import encrypt
from app.core.email import Email, Mailer, send_quietly
from app.core.errors import ApiError
from app.core.ratelimit import SlidingWindowLimiter
from app.core.security import hash_token, new_token
from app.db.models import ClientRequest, ClientRequestFile
from app.domain import towns
from app.domain.client_request import Need, for_companies
from app.domain.filetypes import DOCX, JPEG, PDF, PNG, detect, label
from app.schemas.client_request import DraftIn, RequestFileOut, RequestOut
from app.services.documents import PARIS
from app.services.files import clean_filename, discard_object, infected, measure, scan
from app.services.paper import IMAGES
from app.services.requests import access, client_page
from app.storage.antivirus import VirusScanner
from app.storage.objects import ObjectStorage
from app.workers.queue import JobQueue

logger = logging.getLogger("pilao.requests")

MIN_CHARS, MAX_CHARS = 10, 6000
MAX_FILES, MAX_FILE_BYTES = 5, 10 * 2**20
FILE_TYPES = (PDF, DOCX, JPEG, PNG)
MAX_A_DAY = 300  # everyone together: a flood never spends the AI's credit
PER_ADDRESS, PER_ADDRESS_SECONDS = 8, 3600.0
READING_STALE = timedelta(minutes=6)  # past the queue's timeout (300 s)
CODE_LIVES, CODE_GAP = timedelta(minutes=20), timedelta(seconds=45)
MAX_TRIES, MAX_CODES = 5, 8
_codes = SlidingWindowLimiter(max_calls=10, window_seconds=3600)  # to one address, anyone's
MAX_OPEN_PER_EMAIL = 5
OPEN_DAYS = 30

NOT_FOUND = "Cette demande n'existe pas, ou elle a été effacée."
UNREAD = "Pilao n'a pas pu lire votre demande : remplissez les cases vous-même."
TOO_SHORT = "Décrivez votre besoin en une phrase au moins."
TOO_LONG = f"Votre texte est trop long ({MAX_CHARS} caractères au plus)."
TOO_MANY_FILES = f"Au plus {MAX_FILES} fichiers."
FULL = "Beaucoup de demandes aujourd'hui : réessayez demain."
NO_TRADE = "Pilao n'a pas encore d'entreprises pour ce travail."
UNKNOWN_TOWN = "Choisissez la ville du travail dans la liste."
NO_INDIVIDUALS = "Les demandes des particuliers ne sont pas encore ouvertes."
ALREADY_SENT = "Votre demande est déjà partie."
TOO_SOON = "Un code vient de partir : attendez une minute avant d'en demander un autre."
TOO_MANY_CODES = "Trop de codes demandés : écrivez une nouvelle demande."
TOO_MANY_OPEN = "Vous avez déjà cinq demandes en cours : attendez leurs devis."
NOT_SENT = "Le code n'a pas pu partir : vérifiez votre adresse e-mail."
WRONG_CODE = "Ce n'est pas le bon code."
EXPIRED = "Ce code n'est plus valable : demandez-en un autre."


def by_token(db: Session, token: str, *, hold: bool = False) -> ClientRequest:
    wanted = select(ClientRequest).where(ClientRequest.token_hash == hash_token(token))
    request = db.scalar(wanted.with_for_update() if hold else wanted)
    if request is None:
        raise ApiError(404, "not_found", NOT_FOUND)
    if request.status == "reading" and request.updated_at < datetime.now(UTC) - READING_STALE:
        unread(db, request)
    return request


def files_of(db: Session, request_id: uuid.UUID) -> list[ClientRequestFile]:
    return list(
        db.scalars(
            select(ClientRequestFile)
            .where(ClientRequestFile.request_id == request_id)
            .order_by(ClientRequestFile.position)
        )
    )


def need_of(request: ClientRequest) -> Need | None:
    return Need.model_validate(request.need) if request.need else None


def for_company(request: ClientRequest) -> Need | None:
    """The request as a company reads it: no phone, no e-mail anywhere in it."""
    need = need_of(request)
    return for_companies(need) if need else None


def shown(db: Session, request: ClientRequest) -> RequestOut:
    return RequestOut.model_validate(
        {
            "status": request.status,
            "error": request.error,
            "text": request.text,
            "need": need_of(request),
            "files": [
                RequestFileOut(id=f.id, name=f.filename, image=f.mime in IMAGES)
                for f in files_of(db, request.id)
            ],
            "priorities": request.priorities,
            "kind": request.kind,
            "name": request.name,
            "email": request.email,
            "phone": request.phone,
            "address_line": request.address_line,
            "code_sent": request.code_hash is not None,
            "individuals": request.trial or access.individuals_too(),
            "closes_on": request.closes_on,
            "end_reason": request.end_reason,
            **client_page.quotes_of(db, request),
        }
    )


def follow(queue: JobQueue, request_id: uuid.UUID) -> None:
    """What happened to a request goes on in the worker; without the queue, the next pass."""
    try:
        queue.enqueue_follow_request(request_id)
    except Exception:
        logger.exception("the request %s waits for the next pass", request_id)


# ---------- written -------------------------------------------------------------------------


def _checked(
    deposited: list[tuple[BinaryIO, str | None]], scanner: VirusScanner
) -> list[tuple[BinaryIO, ClientRequestFile]]:
    """Every file looked at before the first one is stored."""
    if len(deposited) > MAX_FILES:
        raise ApiError(422, "too_many_files", TOO_MANY_FILES)
    out = []
    for position, (fileobj, name) in enumerate(deposited):
        size, _ = measure(fileobj, MAX_FILE_BYTES)
        if size == 0:
            raise ApiError(422, "empty_file", "Un des fichiers est vide.")
        kind = detect(fileobj)
        if kind not in FILE_TYPES or kind is None:
            raise ApiError(415, "unsupported_type", f"Formats acceptés : {label(FILE_TYPES)}.")
        if scan(fileobj, scanner) is not None:
            raise infected()
        record = ClientRequestFile(
            position=position,
            filename=clean_filename(name, kind.extension),
            mime=kind.mime,
            size_bytes=size,
        )
        out.append((fileobj, record))
    return out


def start(
    db: Session,
    text: str,
    deposited: list[tuple[BinaryIO, str | None]],
    trial: str | None,
    storage: ObjectStorage,
    scanner: VirusScanner,
    queue: JobQueue,
) -> str:
    """The token of the request's page; its reading starts at once."""
    is_trial = access.check(trial)
    if len(text) < MIN_CHARS:
        raise ApiError(422, "too_short", TOO_SHORT)
    if len(text) > MAX_CHARS:
        raise ApiError(422, "too_long", TOO_LONG)
    a_day = datetime.now(UTC) - timedelta(days=1)
    today = db.scalar(
        select(func.count()).select_from(ClientRequest).where(ClientRequest.created_at > a_day)
    )
    if (today or 0) >= MAX_A_DAY:
        raise ApiError(429, "too_many_requests", FULL)
    files = _checked(deposited, scanner)
    token = new_token()
    request = ClientRequest(
        id=uuid.uuid4(),
        token_hash=hash_token(token),
        secret=encrypt(token, access.PURPOSE),
        text=text,
        trial=is_trial,
        updated_at=datetime.now(UTC),
    )
    stored: list[str] = []
    try:
        for fileobj, record in files:
            record.request_id = request.id
            record.storage_key = f"{request.id}/{uuid.uuid4()}"
            stored.append(record.storage_key)
            storage.put(record.storage_key, fileobj, record.mime)
        db.add(request)
        db.flush()
        db.add_all([record for _, record in files])
        db.commit()
    except Exception:
        db.rollback()
        for key in stored:
            discard_object(storage, key)
        raise
    try:
        queue.enqueue_read_request(request.id)
    except Exception:
        logger.exception("could not enqueue the reading of request %s", request.id)
        unread(db, request)
    return token


def unread(db: Session, request: ClientRequest) -> None:
    """The client fills the form in: a request never waits for the AI."""
    request.status, request.error = "draft", UNREAD
    db.commit()


# ---------- corrected, then sent --------------------------------------------------------------


def _code_hash(request: ClientRequest, code: str) -> str:
    return hashlib.sha256(f"{request.token_hash}:{code}".encode()).hexdigest()


def _ready(data: DraftIn, trial: bool) -> Need:
    """What the companies need to answer, the town as it is really called."""
    need = data.need
    if need.trade is None:
        raise ApiError(422, "no_trade", NO_TRADE)
    town = towns.find(need.postal_code, need.city)
    if town is None or not need.city:
        raise ApiError(422, "unknown_town", UNKNOWN_TOWN)
    if data.kind == "individual" and not (trial or access.individuals_too()):
        raise ApiError(422, "no_individuals", NO_INDIVIDUALS)
    return need.model_copy(update={"postal_code": town.postal_code, "city": town.name})


def send_code(db: Session, token: str, data: DraftIn, mailer: Mailer) -> RequestOut:
    """What the client says is kept, and a code goes to their address."""
    request = by_token(db, token, hold=True)
    if request.status in ("open", "chosen", "closed"):
        raise ApiError(409, "already_sent", ALREADY_SENT)
    need = _ready(data, request.trial)
    now = datetime.now(UTC)
    if request.code_sent_at is not None and now - request.code_sent_at < CODE_GAP:
        raise ApiError(429, "code_too_soon", TOO_SOON)
    if request.codes_sent >= MAX_CODES:
        raise ApiError(429, "too_many_codes", TOO_MANY_CODES)
    email = str(data.email)
    waiting = db.scalar(
        select(func.count())
        .select_from(ClientRequest)
        .where(func.lower(ClientRequest.email) == email.lower(), ClientRequest.status == "open")
    )
    if (waiting or 0) >= MAX_OPEN_PER_EMAIL:
        raise ApiError(409, "too_many_open", TOO_MANY_OPEN)
    _codes.check(email.lower())
    code = f"{secrets.randbelow(10**6):06d}"
    try:
        mailer.send(
            Email(
                to=email,
                subject=f"{code} : votre code Pilao",
                body=(
                    f"Bonjour,\n\nVotre code pour envoyer votre demande : {code}\n\n"
                    "Il est valable 20 minutes. Vous n'avez rien demandé ? Ignorez cet e-mail,"
                    " rien ne partira.\n\nL'équipe Pilao"
                ),
            )
        )
    except Exception as exc:
        logger.warning("the code of request %s did not leave: %s", request.id, exc)
        raise ApiError(503, "code_not_sent", NOT_SENT) from exc
    request.need = need.model_dump(mode="json")
    request.priorities = list(data.priorities)
    request.kind, request.name, request.email = data.kind, data.name, email
    request.phone, request.address_line = data.phone, data.address_line or None
    request.status, request.error = "draft", None
    request.code_hash, request.code_sent_at = _code_hash(request, code), now
    request.codes_sent, request.code_tries = request.codes_sent + 1, 0
    db.commit()
    return shown(db, request)


def confirm(db: Session, token: str, code: str, mailer: Mailer, queue: JobQueue) -> RequestOut:
    """The right code: the request goes to the companies."""
    request = by_token(db, token, hold=True)
    if request.status in ("open", "chosen"):  # pressed twice
        return shown(db, request)
    now = datetime.now(UTC)
    if (
        request.code_hash is None
        or request.code_sent_at is None
        or now - request.code_sent_at > CODE_LIVES
        or request.code_tries >= MAX_TRIES
        or request.status != "draft"
    ):
        raise ApiError(409, "code_expired", EXPIRED)
    if not hmac.compare_digest(request.code_hash, _code_hash(request, code)):
        request.code_tries += 1
        db.commit()
        raise ApiError(422, "wrong_code", WRONG_CODE)
    request.code_hash = None
    request.status, request.opened_at = "open", now
    request.closes_on = now.astimezone(PARIS).date() + timedelta(days=OPEN_DAYS)
    db.commit()
    follow(queue, request.id)
    _tell_sent(request, mailer)
    return shown(db, request)


def _tell_sent(request: ClientRequest, mailer: Mailer) -> None:
    need, url = need_of(request), access.page_url(request)
    if need is None or url is None or request.email is None:
        return
    send_quietly(
        mailer,
        Email(
            to=request.email,
            subject=f"Votre demande est partie : {need.title}",
            body=(
                f"Bonjour,\n\nVotre demande « {need.title} » à {need.city} est partie aux"
                " entreprises qui conviennent. Vous recevrez un e-mail dès le premier devis.\n\n"
                f"Votre page, avec les devis reçus : {url}\n\n"
                "Gardez ce lien pour vous : il ouvre votre demande.\n\nL'équipe Pilao"
            ),
        ),
    )
