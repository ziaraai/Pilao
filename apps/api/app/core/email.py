"""E-mail sending behind a small interface (ADR-032, ADR-091).

* the mail server set in the administration, when there is one;
* else the server's own (``SMTP_HOST``): any SMTP server (the Plesk mail server of the pilot,
  Brevo, Scaleway TEM…), STARTTLS by default, certificate verified;
* ``ConsoleMailer`` otherwise, outside production only: it logs the message;
* in production without SMTP, sending is refused (fail closed: the console would log
  one-shot links in clear and deliver nothing).

A company's own mailbox (``app.services.mailbox``) uses the same ``SmtpMailer``.
"""

import base64
import logging
import smtplib
import socket
import ssl
from dataclasses import dataclass
from email.message import EmailMessage
from email.utils import formataddr, formatdate, make_msgid, parseaddr
from functools import cached_property
from typing import Any, Protocol

from app.core import runtime
from app.core.config import get_settings
from app.core.errors import ApiError
from app.integrations.robot_net import addresses_of, is_public_address

logger = logging.getLogger("pilao.email")


@dataclass(frozen=True)
class Attachment:
    filename: str
    content: bytes
    mime: str  # « application/pdf »


@dataclass(frozen=True)
class Email:
    to: str
    subject: str
    body: str
    attachments: tuple[Attachment, ...] = ()
    reply_to: str | None = None
    bcc: str | None = None  # a hidden copy: added to the recipients, never written in a header
    sender_name: str | None = None  # « Net Pro via Pilao »: the address stays Pilao's


class Mailer(Protocol):
    def send(self, message: Email) -> None: ...


class ConsoleMailer:
    """Local default: logs the message (never used in production)."""

    def send(self, message: Email) -> None:
        files = ", ".join(a.filename for a in message.attachments) or "-"
        logger.info(
            "EMAIL to=%s subject=%s attachments=%s\n%s",
            message.to,
            message.subject,
            files,
            message.body,
        )


class MailRefused(ApiError):
    """The message did not leave: ``reason`` says why, in French, for who can act on it.
    ``recipient``: the address written to is refused, the mail server itself works."""

    def __init__(self, reason: str, recipient: bool = False) -> None:
        super().__init__(503, "email_unavailable", "L'e-mail n'a pas pu être envoyé : réessayez.")
        self.reason, self.recipient = reason, recipient


def written(name: str, address: str) -> str:
    """« Net Pro <contact@netpro.fr> », as a mailbox shows it (a header encodes the accents)."""
    return f"{name} <{address}>" if name else address


def _said(code: int, words: bytes | str) -> str:
    """The server's own answer, short: what its help pages are searched with."""
    text = words.decode("utf-8", "replace") if isinstance(words, bytes) else words
    return f" (réponse du serveur : {code} {' '.join(text.split())[:160]})"


def why(exc: Exception, host: str, port: int) -> str:
    """Why a mail server did not take the message."""
    if isinstance(exc, smtplib.SMTPAuthenticationError):
        said = _said(exc.smtp_code, exc.smtp_error)
        return f"Le serveur refuse l'identifiant ou le mot de passe.{said}"
    if isinstance(exc, smtplib.SMTPSenderRefused):
        said = _said(exc.smtp_code, exc.smtp_error)
        return f"Le serveur refuse d'envoyer au nom de cette adresse.{said}"
    if isinstance(exc, smtplib.SMTPRecipientsRefused):
        code, words = next(iter(exc.recipients.values()))
        return f"Le serveur refuse l'adresse du destinataire.{_said(code, words)}"
    if isinstance(exc, smtplib.SMTPNotSupportedError):
        return f"Ce serveur ne propose pas la sécurité choisie sur le port {port}."
    if isinstance(exc, smtplib.SMTPServerDisconnected):
        return "Le serveur a coupé la connexion : vérifiez le port et la sécurité."
    if isinstance(exc, smtplib.SMTPResponseException):
        return f"Le serveur a refusé le message.{_said(exc.smtp_code, exc.smtp_error)}"
    if isinstance(exc, ssl.SSLCertVerificationError):
        return (
            f"Le certificat de ce serveur n'est pas valable pour « {host} » : demandez à votre "
            "hébergeur le nom exact du serveur d'envoi."
        )
    if isinstance(exc, ssl.SSLError):
        return "La sécurité choisie ne va pas avec ce port : 465 avec SSL, 587 avec STARTTLS."
    if isinstance(exc, socket.gaierror):
        return f"Serveur introuvable : vérifiez son nom (« {host} »)."
    if isinstance(exc, OSError):
        return f"Le serveur « {host} » ne répond pas sur le port {port}."
    return "Le serveur n'a pas accepté l'envoi."


def public_address(host: str) -> str:
    """The address of a company's own mail server, checked: never one of our network (a
    company writes the name it wants)."""
    found = addresses_of(host)
    if not found:
        raise MailRefused(f"Serveur introuvable : vérifiez son nom (« {host} »).")
    if not all(is_public_address(address) for address in found):
        raise MailRefused("Ce serveur n'a pas d'adresse publique.")
    return next((address for address in found if ":" not in address), found[0])


class _ToAddress(smtplib.SMTP):
    """Connects to the address checked beforehand, whatever the name answers since; the
    certificate is still checked against the name."""

    def __init__(self, address: str, host: str, port: int, timeout: float) -> None:
        self._address = address
        super().__init__(host, port, timeout=timeout)

    def _get_socket(self, host: str, port: int, timeout: float) -> socket.socket:
        return socket.create_connection((self._address, port), timeout)


class _ToAddressTls(smtplib.SMTP_SSL):
    def __init__(
        self, address: str, host: str, port: int, timeout: float, context: ssl.SSLContext
    ) -> None:
        self._address, self._name = address, host
        super().__init__(host, port, timeout=timeout, context=context)

    def _get_socket(self, host: str, port: int, timeout: float) -> socket.socket:
        raw = socket.create_connection((self._address, port), timeout)
        return self.context.wrap_socket(raw, server_hostname=self._name)


def _login(smtp: smtplib.SMTP, user: str, password: str) -> None:
    if (user + password).isascii():
        smtp.login(user, password)
        return
    # smtplib writes ASCII only; a mail server reads UTF-8 (RFC 4616): « é » or « € »
    smtp.ehlo_or_helo_if_needed()
    said = base64.b64encode(f"\0{user}\0{password}".encode()).decode()
    code, words = smtp.docmd("AUTH", f"PLAIN {said}")
    if code != 235:
        raise smtplib.SMTPAuthenticationError(code, words)


class SmtpMailer:
    """Plain-text e-mails through an SMTP server; one connection per message (low volume).
    ``tls``: encrypted from the start (port 465), else STARTTLS (587). ``address``: where to
    connect, checked beforehand (``public_address``)."""

    def __init__(
        self,
        host: str,
        port: int,
        sender: str,
        user: str = "",
        password: str = "",
        starttls: bool = True,
        verify_tls: bool = True,
        timeout: float = 20.0,
        tls: bool = False,
        address: str | None = None,
    ) -> None:
        self._host, self._port, self.sender = host, port, sender
        self._user, self._password = user, password
        self._starttls, self._verify, self._tls = starttls and not tls, verify_tls, tls
        self._timeout, self._address = timeout, address

    @cached_property
    def _context(self) -> ssl.SSLContext:
        context = ssl.create_default_context()  # read only when an e-mail leaves: it is slow
        if not self._verify:  # only for the server's own mail system: the hop stays local
            context.check_hostname = False
            context.verify_mode = ssl.CERT_NONE
        return context

    def _open(self) -> smtplib.SMTP:
        host, port, timeout = self._host, self._port, self._timeout
        if self._address is not None:
            if self._tls:
                return _ToAddressTls(self._address, host, port, timeout, self._context)
            return _ToAddress(self._address, host, port, timeout)
        if self._tls:
            return smtplib.SMTP_SSL(host, port, timeout=timeout, context=self._context)
        return smtplib.SMTP(host, port, timeout=timeout)

    def send(self, message: Email) -> None:
        msg = EmailMessage()
        sender = self.sender
        if message.sender_name:
            sender = formataddr((message.sender_name, parseaddr(self.sender)[1]))
        msg["From"], msg["To"], msg["Subject"] = sender, message.to, message.subject
        if message.reply_to:
            msg["Reply-To"] = message.reply_to
        msg["Date"] = formatdate(localtime=False)
        msg["Message-ID"] = make_msgid(domain=self.sender.rsplit("@", 1)[-1].strip("> "))
        msg.set_content(message.body)  # UTF-8, French accents included
        for item in message.attachments:
            main, sub = item.mime.split("/", 1)
            msg.add_attachment(item.content, maintype=main, subtype=sub, filename=item.filename)
        recipients = [message.to] + ([message.bcc] if message.bcc else [])
        try:
            with self._open() as smtp:
                if self._starttls:
                    smtp.starttls(context=self._context)
                if self._user:
                    _login(smtp, self._user, self._password)
                refused = smtp.send_message(msg, to_addrs=recipients) or {}
                if message.to in refused:  # the hidden copy alone was taken
                    raise smtplib.SMTPRecipientsRefused({message.to: refused[message.to]})
        except (OSError, smtplib.SMTPException) as exc:
            logger.exception("e-mail to %s not sent", message.to)
            nobody = isinstance(exc, smtplib.SMTPRecipientsRefused)
            raise MailRefused(why(exc, self._host, self._port), recipient=nobody) from exc


def send_quietly(mailer: Mailer, message: Email) -> bool:
    """For automatic messages (alerts, notices): a failure is logged, never raised, so one
    unreachable mail server cannot stop the hourly run for everyone."""
    try:
        mailer.send(message)
        return True
    except Exception:
        logger.exception("automatic e-mail to %s not sent", message.to)
        return False


SMTP_SERVER, SMTP_PASSWORD = "smtp.server", "smtp.password"


def admin_server() -> dict[str, Any] | None:
    """The mail server set in the administration (tried with a real e-mail before it was kept);
    none when its password cannot be read any more: Pilao's e-mails must still leave."""
    kept = runtime.effective(SMTP_SERVER)
    if not isinstance(kept, dict) or not kept.get("host"):
        return None
    return kept if runtime.secret(SMTP_PASSWORD) else None


def mailer_from(server: dict[str, Any], password: str) -> SmtpMailer:
    return SmtpMailer(
        server["host"],
        server["port"],
        formataddr((server.get("sender_name") or "", server["sender_address"])),
        server["user"],
        password,
        starttls=server["security"] == "starttls",
        tls=server["security"] == "ssl",
    )


def platform_address() -> str:
    """The address Pilao's own e-mails leave from."""
    kept = admin_server()
    return str(kept["sender_address"]) if kept else parseaddr(get_settings().smtp_from)[1]


def get_mailer() -> Mailer:
    """The administration's mail server, else the server's (read at each call: a change there
    reaches every process in under a minute, without a restart)."""
    kept = admin_server()
    if kept is not None:
        return mailer_from(kept, runtime.secret(SMTP_PASSWORD))
    s = get_settings()
    if s.smtp_host:
        return SmtpMailer(
            s.smtp_host,
            s.smtp_port,
            s.smtp_from,
            s.smtp_user,
            s.smtp_password,
            s.smtp_starttls,
            s.smtp_verify_tls,
        )
    if s.environment == "production":
        raise ApiError(503, "email_unavailable", "L'envoi d'e-mails n'est pas encore configuré.")
    return ConsoleMailer()
