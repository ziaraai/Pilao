"""A real little mail server on this machine, for the tests and the journey: TLS from the start
(« ssl ») or STARTTLS, one account, and what it was given. Its certificate is made on the spot.

    python -m tests.smtp_server FOLDER --port 5465

serves the journey: the certificate goes to FOLDER/localhost.pem (``SSL_CERT_FILE`` of the API
and the workers), each message received is a line of FOLDER/smtp.log."""

import argparse
import base64
import datetime as dt
import json
import socketserver
import ssl
import threading
from email import message_from_bytes
from email.message import EmailMessage
from email.policy import default
from ipaddress import ip_address
from pathlib import Path
from typing import Any, ClassVar, Literal, Self, cast

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import NameOID

USER, PASSWORD = "contact@netpro.fr", "Boite-2026!"


def certificate(folder: Path, name: str = "localhost") -> Path:
    """A certificate for ``name`` and its key, in one file."""
    key = ec.generate_private_key(ec.SECP256R1())
    who = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, name)])
    names = [x509.DNSName(name), x509.IPAddress(ip_address("127.0.0.1"))]
    now = dt.datetime.now(dt.UTC)
    made = (
        x509.CertificateBuilder()
        .subject_name(who)
        .issuer_name(who)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - dt.timedelta(days=1))
        .not_valid_after(now + dt.timedelta(days=2))
        .add_extension(x509.SubjectAlternativeName(names), critical=False)
        .add_extension(x509.BasicConstraints(ca=True, path_length=None), critical=True)
        .sign(key, hashes.SHA256())
    )
    path = folder / f"{name}.pem"
    path.write_bytes(
        key.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption(),
        )
        + made.public_bytes(serialization.Encoding.PEM)
    )
    return path


class _Talk(socketserver.StreamRequestHandler):
    server: "MailServer"

    def say(self, line: str) -> None:
        self.wfile.write(line.encode() + b"\r\n")

    def handle(self) -> None:
        mail = self.server
        if mail.tls == "ssl":
            self._secure()
        self.say("220 essai")
        known = False
        while raw := self.rfile.readline():  # a new one after STARTTLS
            line = raw.decode().strip()
            verb = line.split(" ")[0].upper()
            if verb == "EHLO":
                self.say("250-essai")
                if mail.tls == "starttls" and not isinstance(self.request, ssl.SSLSocket):
                    self.say("250-STARTTLS")
                self.say("250 AUTH PLAIN")
            elif verb == "STARTTLS":
                self.say("220 allez-y")
                self._secure()
            elif verb == "AUTH":
                given = base64.b64decode(line.split(" ")[2]).decode().split("\0")[1:]
                known = given == [mail.user, mail.password]
                self.say("235 oui" if known else "535 5.7.8 Authentication failed")
            elif verb == "MAIL":
                self.say("250 oui" if known else "530 5.7.0 Authentication required")
            elif verb == "RCPT":
                address = line.split("<")[1].split(">")[0]
                refused = address in mail.unknown
                if not refused:
                    mail.recipients.append(address)
                self.say("550 5.1.1 User unknown" if refused else "250 oui")
            elif verb == "DATA":
                self.say("354 allez-y")
                body = b"".join(iter(self.rfile.readline, b".\r\n"))
                mail.receive(cast(EmailMessage, message_from_bytes(body, policy=default)))
                self.say("250 merci")
            elif verb == "QUIT":
                self.say("221 au revoir")
                return
            else:
                self.say("250 oui")

    def _secure(self) -> None:
        self.request: Any = self.server.context.wrap_socket(self.request, server_side=True)
        self.rfile, self.wfile = self.request.makefile("rb"), self.request.makefile("wb", 0)


class MailServer(socketserver.ThreadingTCPServer):
    allow_reuse_address = True
    daemon_threads = True
    timeout: ClassVar[int] = 5  # type: ignore[misc]

    def __init__(
        self, cert: Path, tls: Literal["ssl", "starttls"] = "starttls", port: int = 0
    ) -> None:
        super().__init__(("127.0.0.1", port), _Talk)
        self.tls, self.user, self.password = tls, USER, PASSWORD
        self.context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        self.context.load_cert_chain(cert)
        self.received: list[EmailMessage] = []
        self.recipients: list[str] = []
        self.unknown: set[str] = set()

    def receive(self, message: EmailMessage) -> None:
        self.received.append(message)

    @property
    def port(self) -> int:
        return int(self.server_address[1])

    def handle_error(self, request: Any, client_address: Any) -> None:
        pass  # a caller that refuses our certificate hangs up: expected

    def __enter__(self) -> Self:
        threading.Thread(target=self.serve_forever, daemon=True).start()
        return self

    def __exit__(self, *_: object) -> None:
        self.shutdown()
        self.server_close()


class _Journey(MailServer):
    log: Path

    def receive(self, message: EmailMessage) -> None:
        files = [part.get_filename() for part in message.iter_attachments()]
        text = message.get_body(("plain",))
        line = {
            **{h: str(message[h]) for h in ("From", "To", "Subject")},
            "files": files,
            "body": text.get_content() if text else "",
        }
        with self.log.open("a", encoding="utf-8") as out:
            out.write(json.dumps(line, ensure_ascii=False) + "\n")


if __name__ == "__main__":
    asked = argparse.ArgumentParser()
    asked.add_argument("folder", type=Path)
    asked.add_argument("--port", type=int, default=5465)
    options = asked.parse_args()
    server = _Journey(certificate(options.folder), "ssl", options.port)
    server.log = options.folder / "smtp.log"
    server.log.write_text("", encoding="utf-8")
    server.serve_forever()
