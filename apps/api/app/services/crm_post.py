"""A document asked to leave before its PDF is made leaves with it (ADR-077): the worker sends
it as soon as the file is ready, and tells how it ended in the conversation that asked."""

import logging
import uuid
from datetime import UTC, datetime
from typing import Literal, cast

from sqlalchemy.orm import Session

from app.core.email import Mailer
from app.core.errors import ApiError
from app.core.tenancy import scope_session
from app.db.models import CrmInvoice, CrmOrder, Quote, User
from app.schemas.crm_billing import InvoiceMailIn
from app.services import crm_invoice_mail, crm_order_files, crm_quote_mail
from app.services.assistant import follow
from app.storage.objects import ObjectStorage

logger = logging.getLogger("pilao.crm.post")
Posted = Literal["quote", "invoice", "order"]
Document = Quote | CrmInvoice | CrmOrder
_TABLES: dict[Posted, type[Quote] | type[CrmInvoice] | type[CrmOrder]] = {
    "quote": Quote,
    "invoice": CrmInvoice,
    "order": CrmOrder,
}
_NAMES = {"quote": "Le devis", "invoice": "La facture", "order": "Le bon de commande"}
_SENDERS = {
    "quote": crm_quote_mail.send,
    "invoice": crm_invoice_mail.send,
    "order": crm_order_files.send,
}
FAILED = "Son envoi a échoué : réessayez depuis sa page."


def _held(db: Session, kind: Posted, record_id: uuid.UUID) -> Document | None:
    """The row, locked and read again: the worker may be finishing its file right now."""
    record = db.get(_TABLES[kind], record_id, with_for_update=True, populate_existing=True)
    return cast(Document | None, record)


def _making(record: Document) -> bool:
    if isinstance(record, Quote):
        return record.status == "drafting"
    return record.file_status == "making"


def _broken(record: Document) -> str | None:
    if isinstance(record, Quote):
        return record.error if record.status == "error" else None
    return record.file_error if record.file_status == "error" else None


def deliver(
    db: Session,
    user: User,
    kind: Posted,
    record_id: uuid.UUID,
    data: InvoiceMailIn,
    mailer: Mailer,
    storage: ObjectStorage,
) -> uuid.UUID | None:
    """Sent now: None. Its file is being made: it leaves with it, and the work to follow."""
    record = _held(db, kind, record_id)
    if record is None:
        raise ApiError(404, "not_found", "Document introuvable.")
    if not _making(record):
        _SENDERS[kind](db, user, record_id, data, mailer, storage)
        return None
    work = uuid.uuid4()
    record.mail_waiting = {
        **data.model_dump(mode="json"),
        "user_id": str(user.id),
        "work": str(work),
        "asked_at": datetime.now(UTC).isoformat(),
    }
    db.commit()
    return work


def send_waiting(
    db: Session, kind: Posted, record_id: uuid.UUID, mailer: Mailer, storage: ObjectStorage
) -> None:
    """After the file of a document was made, or could not be: the e-mail that waited for it.
    Taken off the document first: a mail server that fails cannot make it leave twice."""
    record = _held(db, kind, record_id)
    if record is None or record.mail_waiting is None or _making(record):
        db.rollback()
        return
    scope_session(db, record.org_id)
    waiting, broken, name = record.mail_waiting, _broken(record), f"{_NAMES[kind]} {record.number}"
    record.mail_waiting = None
    db.commit()
    data = InvoiceMailIn(**{k: waiting[k] for k in ("to", "subject", "message")})
    user = db.get(User, uuid.UUID(waiting["user_id"]))
    problem = broken
    late = datetime.now(UTC) - datetime.fromisoformat(waiting["asked_at"]) > follow.LONGEST
    if broken is None and (user is None or late):  # a file made again days later sends nothing
        problem = FAILED
    elif broken is None and user is not None:
        try:
            _SENDERS[kind](db, user, record_id, data, mailer, storage)
        except ApiError as exc:
            db.rollback()
            problem = exc.message
        except Exception:
            logger.exception("%s %s did not leave", kind, record_id)
            db.rollback()
            problem = FAILED
    text = f"{name} est parti{'e' if kind == 'invoice' else ''} à {data.to}."
    if problem is not None:
        text = f"{name} n'est pas parti{'e' if kind == 'invoice' else ''}. {problem}"
    follow.tell(db, uuid.UUID(waiting["work"]), text)
    db.commit()
