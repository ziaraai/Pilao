"""The mailbox a company's quotes, invoices, reminders and orders leave by (ADR-091). Without
one they leave from Pilao's address, « {company} via Pilao ». With one, never by another way
in silence: a sending that fails is told, with its reason. The e-mails about the accounts
always stay Pilao's."""

import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core import crypto
from app.core.config import get_settings
from app.core.email import (
    Attachment,
    Email,
    Mailer,
    MailRefused,
    SmtpMailer,
    platform_address,
    public_address,
    written,
)
from app.core.errors import ApiError
from app.db.models import AuditLog, Organization, OrgMailbox, User
from app.domain import mail_providers
from app.integrations.mx import MxLookup
from app.schemas.mailbox import MailboxGuessOut, MailboxIn, MailboxOut, MailboxTestOut

PORTS = (465, 587, 2525)
TRIES, TRIES_WITHIN = 10, timedelta(hours=1)
BAD_PORT = "Port 465 (SSL), 587 ou 2525 (STARTTLS) seulement."
NO_PASSWORD = "Saisissez le mot de passe de cette boîte."
TOO_MANY = "Trop d'essais : réessayez dans une heure."
UNREADABLE = "Son mot de passe ne peut plus être lu : saisissez-le de nouveau."
NO_MAILBOX = "Aucune boîte n'est enregistrée."
OWN_DOMAIN = "Le serveur de votre propre domaine. " + mail_providers.SAME
SUBJECT = "Essai d'envoi depuis {address}"
BODY = (
    "Bonjour,\n\nCet e-mail est un essai : vos devis, vos factures, vos relances et vos bons de "
    "commande partiront désormais de cette adresse, au nom de « {name} ».\n\n"
    "S'il est arrivé dans les indésirables, demandez à votre hébergeur de vérifier les réglages "
    "SPF et DKIM de votre domaine.\n\nPilao"
)


def _purpose(org_id: uuid.UUID) -> str:
    return f"org_mailbox:{org_id}"


def mailbox_of(db: Session, org_id: uuid.UUID) -> OrgMailbox | None:
    return db.scalar(select(OrgMailbox).where(OrgMailbox.org_id == org_id))


def sender_of(db: Session, org: Organization) -> str:
    """Who a document sent by the company comes from, as its client reads it."""
    box = mailbox_of(db, org.id)
    if box is None:
        return written(f"{org.name} via Pilao", platform_address())
    return written(box.sender_name, box.address)


def _mailer(
    sender: str, host: str, port: int, security: str, username: str, password: str
) -> SmtpMailer:
    """The name of the server is checked now, and the connection goes to the address checked."""
    allowed = get_settings().company_mail_allow_private_hosts
    return SmtpMailer(
        host,
        port,
        sender,
        username,
        password,
        starttls=security == "starttls",
        tls=security == "ssl",
        address=None if allowed else public_address(host),
    )


def _password(box: OrgMailbox) -> str:
    try:
        return crypto.decrypt(box.secret, _purpose(box.org_id))
    except crypto.DecryptError:
        raise MailRefused(UNREADABLE) from None


def _send_by(box: OrgMailbox, email: Email) -> None:
    password = _password(box)
    _mailer(box.address, box.host, box.port, box.security, box.username, password).send(email)


def post(
    db: Session,
    org: Organization,
    mailer: Mailer,
    company: str,
    *,
    to: str,
    subject: str,
    body: str,
    attachments: tuple[Attachment, ...],
) -> None:
    """A document of the company leaves, a hidden copy to itself: by its own mailbox when it
    has one, else by Pilao's, the answers going to ``company``. Nothing is recorded when it
    does not leave (a 503)."""
    email = Email(to=to, subject=subject, body=body, attachments=attachments)
    box = mailbox_of(db, org.id)
    if box is None:
        name = f"{org.name} via Pilao"
        mailer.send(_with(email, reply_to=company, bcc=company, sender_name=name))
        return
    try:
        _send_by(box, _with(email, bcc=box.address, sender_name=box.sender_name))
    except MailRefused as exc:
        if not exc.recipient:
            box.last_error, box.last_error_at = exc.reason, datetime.now(UTC)
            db.commit()
        where = "" if exc.recipient else " À corriger dans « Réglages », « Envoi des e-mails »."
        raise ApiError(
            503,
            "mailbox_refused",
            f"Rien n'est parti de {box.address}. {exc.reason}{where}",
        ) from None
    box.last_error = box.last_error_at = None


def _with(email: Email, *, bcc: str, sender_name: str, reply_to: str | None = None) -> Email:
    return Email(
        email.to,
        email.subject,
        email.body,
        email.attachments,
        reply_to=reply_to,
        bcc=bcc,
        sender_name=sender_name,
    )


# ---------- settings ------------------------------------------------------------------


def out(db: Session, user: User, org: Organization, tried_to: str | None = None) -> MailboxOut:
    box, admin = mailbox_of(db, org.id), user.role == "org_admin"
    sender = sender_of(db, org)
    if box is None:
        return MailboxOut(active=False, can_edit=admin, sender=sender)
    seen = MailboxOut(
        active=True,
        can_edit=admin,
        sender=sender,
        address=box.address,
        sender_name=box.sender_name,
        last_error=box.last_error,
        last_error_at=box.last_error_at,
        tried_to=tried_to,
    )
    if not admin:
        return seen
    return seen.model_copy(
        update={
            "host": box.host,
            "port": box.port,
            "security": box.security,
            "username": box.username,
            "tried_at": box.tried_at,
        }
    )


def guess(address: str, lookup: MxLookup) -> MailboxGuessOut:
    """The mail server of an address, so that its password is all there is to type."""
    known = mail_providers.by_domain(address)
    mx = [] if known else lookup(mail_providers.domain_of(address))
    found = known or mail_providers.find(address, mx)
    if found is not None:
        return MailboxGuessOut(
            provider=found.label,
            host=found.host,
            port=found.port,
            security=found.security,
            username=address,
            help=found.help,
        )
    own = mail_providers.own_host(address, mx)
    return MailboxGuessOut(
        provider=None,
        host=own or "",
        port=465,
        security="ssl",
        username=address,
        help=OWN_DOMAIN if own else mail_providers.UNKNOWN,
    )


def _count_a_try(db: Session, user: User, org: Organization, host: str, address: str) -> None:
    """Noted before the server is reached, so that Pilao cannot be used to search passwords."""
    since = datetime.now(UTC) - TRIES_WITHIN
    tries = db.scalar(
        select(func.count(AuditLog.id)).where(
            AuditLog.org_id == org.id,
            AuditLog.entity == "org_mailbox",
            AuditLog.action == "try",
            AuditLog.at > since,
        )
    )
    if (tries or 0) >= TRIES:
        raise ApiError(429, "too_many_tries", TOO_MANY)
    _audit(db, user, org, "try", {"host": host, "address": address})
    db.commit()


def _audit(db: Session, user: User, org: Organization, action: str, meta: dict[str, str]) -> None:
    db.add(AuditLog(org_id=org.id, user_id=user.id, action=action, entity="org_mailbox", meta=meta))


def _trial(user: User, address: str, name: str) -> Email:
    return Email(
        user.email,
        SUBJECT.format(address=address),
        BODY.format(name=name),
        sender_name=name,
    )


def save(db: Session, user: User, org: Organization, data: MailboxIn) -> MailboxOut:
    """A real e-mail to the person who sets it first; kept only once it has left."""
    if data.port not in PORTS and not get_settings().company_mail_allow_private_hosts:
        raise ApiError(422, "bad_port", BAD_PORT)
    box, address = mailbox_of(db, org.id), str(data.address)
    password = data.password
    if not password:
        same = box is not None and (box.host, box.username) == (data.host, data.username)
        if box is None or not same:  # the one kept never goes to another server
            raise ApiError(422, "no_password", NO_PASSWORD)
        password = _password_or_ask(box)
    _count_a_try(db, user, org, data.host, address)
    try:
        mailer = _mailer(address, data.host, data.port, data.security, data.username, password)
        mailer.send(_trial(user, address, data.sender_name))
    except MailRefused as exc:
        raise ApiError(422, "mailbox_refused", exc.reason) from None
    db.scalar(select(Organization.id).where(Organization.id == org.id).with_for_update())
    box = mailbox_of(db, org.id) or OrgMailbox(org_id=org.id)
    box.address, box.sender_name = address, data.sender_name
    box.host, box.port, box.security = data.host, data.port, data.security
    box.username, box.secret = data.username, crypto.encrypt(password, _purpose(org.id))
    box.tried_at, box.updated_by = datetime.now(UTC), user.id
    box.last_error = box.last_error_at = None
    db.add(box)
    _audit(db, user, org, "save", {"host": data.host, "address": address})
    db.commit()
    return out(db, user, org, tried_to=user.email)


def _password_or_ask(box: OrgMailbox) -> str:
    try:
        return _password(box)
    except MailRefused:
        raise ApiError(422, "no_password", NO_PASSWORD) from None


def try_again(db: Session, user: User, org: Organization) -> MailboxTestOut:
    """« Envoyer un e-mail d'essai »: with the mailbox kept, the reason when it fails."""
    box = mailbox_of(db, org.id)
    if box is None:
        raise ApiError(404, "no_mailbox", NO_MAILBOX)
    _count_a_try(db, user, org, box.host, box.address)
    error = None
    try:
        _send_by(box, _trial(user, box.address, box.sender_name))
    except MailRefused as exc:
        error = exc.reason
    box.last_error, box.last_error_at = error, datetime.now(UTC) if error else None
    if error is None:
        box.tried_at = datetime.now(UTC)
    db.commit()
    return MailboxTestOut(ok=error is None, to=user.email, error=error)


def remove(db: Session, user: User, org: Organization) -> None:
    """Back to Pilao's sending; the password is erased."""
    box = mailbox_of(db, org.id)
    if box is None:
        return
    _audit(db, user, org, "remove", {"host": box.host, "address": box.address})
    db.delete(box)
    db.commit()
