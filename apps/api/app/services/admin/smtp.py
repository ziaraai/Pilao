"""« Envoi des e-mails » (ADR-091): the mail server every e-mail of Pilao leaves by. Kept only
once a real e-mail, to the administrator, has left by it; its password encrypted, never shown."""

from email.utils import parseaddr
from typing import Any

from sqlalchemy.orm import Session

from app.core import crypto, runtime
from app.core.admin_deps import AdminContext
from app.core.config import get_settings
from app.core.email import (
    SMTP_PASSWORD,
    SMTP_SERVER,
    Email,
    Mailer,
    MailRefused,
    admin_server,
    get_mailer,
    mailer_from,
    written,
)
from app.core.errors import ApiError
from app.db.models import PlatformAdmin, PlatformSetting
from app.schemas.admin import SmtpIn, SmtpOut, SmtpTestOut
from app.services.admin import audit
from app.services.admin import auth as admin_auth
from app.services.admin.settings import done, store

SUBJECT = "Essai d'envoi de Pilao"
BODY = (
    "Bonjour,\n\nCet e-mail est un essai : l'envoi des e-mails de Pilao fonctionne.\n"
    "S'il est arrivé dans les indésirables, vérifiez les réglages SPF et DKIM du domaine.\n\n"
    "L'équipe Pilao"
)
NO_PASSWORD = "Saisissez le mot de passe de ce serveur."


def smtp_out(tried_to: str | None = None) -> SmtpOut:
    kept = runtime.effective(SMTP_SERVER)
    kept = kept if isinstance(kept, dict) and kept.get("host") else None
    unreadable = kept is not None and admin_server() is None
    if kept is not None and not unreadable:
        updated = runtime.snapshot().updated.get(SMTP_SERVER)
        return SmtpOut(
            source="admin",
            sender=written(kept["sender_name"], kept["sender_address"]),
            updated_at=updated[0] if updated else None,
            tried_to=tried_to,
            **kept,
        )
    s = get_settings()
    name, address = parseaddr(s.smtp_from)
    return SmtpOut(
        source="server" if s.smtp_host else "none",
        host=s.smtp_host,
        port=s.smtp_port,
        security="starttls" if s.smtp_starttls else "none",
        user=s.smtp_user,
        sender=s.smtp_from,
        sender_name=name,
        sender_address=address,
        unreadable=unreadable,
    )


def _password(data: SmtpIn) -> str:
    """The one typed, or the one kept: never sent to another server than its own."""
    if data.password:
        return data.password
    kept = runtime.effective(SMTP_SERVER)
    same = isinstance(kept, dict) and (kept.get("host"), kept.get("user")) == (
        data.host,
        data.user,
    )
    password = runtime.secret(SMTP_PASSWORD) if same else ""
    if not password:
        raise ApiError(422, "no_password", NO_PASSWORD)
    return password


def set_smtp(db: Session, ctx: AdminContext, data: SmtpIn, ip: str | None) -> SmtpOut:
    """A real e-mail to the administrator first, then the authenticator code (whoever sets it
    reads every one-shot link), then kept."""
    server: dict[str, Any] = data.model_dump(exclude={"password", "code"})
    password = _password(data)
    try:
        mailer_from(server, password).send(Email(ctx.admin.email, SUBJECT, BODY))
    except MailRefused as exc:
        raise ApiError(422, "smtp_refused", exc.reason) from None
    admin_auth.confirm_code(db, ctx.admin, ctx.session, data.code, ip)
    store(db, SMTP_SERVER, ctx.admin, value=server)
    store(db, SMTP_PASSWORD, ctx.admin, secret=crypto.encrypt(password, SMTP_PASSWORD))
    meta = {"host": data.host, "port": data.port, "sender": str(data.sender_address)}
    audit.record(db, "smtp_changed", admin=ctx.admin, ip=ip, meta=meta)
    done(db)
    return smtp_out(tried_to=ctx.admin.email)


def reset_smtp(db: Session, admin: PlatformAdmin, ip: str | None) -> None:
    """Back to the server's own mail server."""
    rows = [db.get(PlatformSetting, name) for name in (SMTP_SERVER, SMTP_PASSWORD)]
    if not any(rows):
        return
    for row in rows:
        if row is not None:
            db.delete(row)
    audit.record(db, "smtp_reset", admin=admin, ip=ip, meta={})
    done(db)


def try_smtp(admin: PlatformAdmin) -> SmtpTestOut:
    """« Envoyer un e-mail d'essai »: with the mail server in use, the reason when it fails."""
    error = None
    try:
        mailer: Mailer = get_mailer()
        mailer.send(Email(admin.email, SUBJECT, BODY))
    except MailRefused as exc:
        error = exc.reason
    except ApiError as exc:
        error = exc.message
    return SmtpTestOut(ok=error is None, to=admin.email, error=error)
