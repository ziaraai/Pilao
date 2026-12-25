"""Sending through a real mail server (ADR-091): TLS from the start or STARTTLS, the reason of
a refusal in French, and a company's own server never on our network."""

from pathlib import Path

import pytest

from app.core import email as email_mod
from app.core.email import Email, MailRefused, SmtpMailer, public_address
from tests.smtp_server import PASSWORD, USER, MailServer, certificate

HELLO = Email(to="client@example.fr", subject="Devis D-2026-0001", body="Bonjour, à bientôt.")


@pytest.fixture
def cert(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    path = certificate(tmp_path)
    monkeypatch.setenv("SSL_CERT_FILE", str(path))  # known to this process only
    return path


def mailer(server: MailServer, password: str = PASSWORD, **options: object) -> SmtpMailer:
    return SmtpMailer(
        "localhost",
        server.port,
        f"Net Pro <{USER}>",
        USER,
        password,
        starttls=server.tls == "starttls",
        tls=server.tls == "ssl",
        timeout=5,
        **options,  # type: ignore[arg-type]
    )


@pytest.mark.parametrize("tls", ["ssl", "starttls"])
@pytest.mark.parametrize("address", [None, "127.0.0.1"])
def test_an_e_mail_leaves(cert: Path, tls: str, address: str | None) -> None:
    with MailServer(cert, tls) as server:  # type: ignore[arg-type]
        mailer(server, address=address).send(HELLO)
        [message] = server.received
    assert message["From"] == f"Net Pro <{USER}>" and message["Subject"] == HELLO.subject
    assert message.get_content().strip() == HELLO.body
    assert server.recipients == ["client@example.fr"]


def refusal(server: MailServer, sent: Email = HELLO, **options: object) -> str:
    with pytest.raises(MailRefused) as err:
        mailer(server, **options).send(sent)  # type: ignore[arg-type]
    assert err.value.message == "L'e-mail n'a pas pu être envoyé : réessayez."
    assert server.received == []
    return err.value.reason


def test_the_reason_of_a_refusal_is_told(cert: Path) -> None:
    with MailServer(cert) as server:
        wrong = refusal(server, password="faux")
        assert "identifiant ou le mot de passe" in wrong and "535" in wrong
        assert PASSWORD not in wrong and "faux" not in wrong
        server.unknown.add("client@example.fr")
        assert "l'adresse du destinataire" in refusal(server)
    gone = refusal(server)  # nobody answers there any more
    assert "ne répond pas" in gone and str(server.port) in gone


def test_a_client_refused_is_never_called_sent(cert: Path) -> None:
    """The server takes the company's hidden copy and refuses the client: it did not leave."""
    copied = Email(to="client@example.fr", subject="s", body="b", bcc=USER)
    with MailServer(cert) as server:
        server.unknown.add("client@example.fr")
        with pytest.raises(MailRefused) as err:
            mailer(server).send(copied)
        assert err.value.recipient and "l'adresse du destinataire" in err.value.reason
        server.unknown = {USER}  # the copy alone refused: the client has it
        mailer(server).send(copied)
        assert server.recipients[-1] == "client@example.fr"


def test_a_certificate_that_is_not_theirs_is_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("SSL_CERT_FILE", raising=False)
    with MailServer(certificate(tmp_path)) as server:
        assert "certificat" in refusal(server)


def test_the_security_that_does_not_fit_the_port_is_told(cert: Path) -> None:
    with MailServer(cert, "starttls") as server, pytest.raises(MailRefused) as err:
        SmtpMailer("localhost", server.port, USER, USER, PASSWORD, tls=True, timeout=5).send(HELLO)
    assert "sécurité" in err.value.reason and "465" in err.value.reason


@pytest.mark.parametrize(
    ("answers", "kept"),
    [
        (["188.165.47.122"], "188.165.47.122"),
        (["2001:41d0::1", "188.165.47.122"], "188.165.47.122"),  # the containers have no IPv6
        (["10.0.0.4"], None),
        (["188.165.47.122", "127.0.0.1"], None),  # one inside is enough to refuse
        (None, None),
    ],
)
def test_a_company_s_server_is_a_public_one(
    monkeypatch: pytest.MonkeyPatch, answers: list[str] | None, kept: str | None
) -> None:
    monkeypatch.setattr(email_mod, "addresses_of", lambda host: answers)
    if kept is not None:
        assert public_address("ssl0.ovh.net") == kept
        return
    with pytest.raises(MailRefused) as err:
        public_address("ssl0.ovh.net")
    assert "introuvable" in err.value.reason if answers is None else "publique" in err.value.reason


@pytest.mark.parametrize("tls", ["ssl", "starttls"])
def test_a_password_with_an_accent(cert: Path, tls: str) -> None:
    with MailServer(cert, tls) as server:  # type: ignore[arg-type]
        server.password = "Été-2026-€"
        mailer(server, password="Été-2026-€").send(HELLO)
        assert len(server.received) == 1
        server.received.clear()
        assert "identifiant ou le mot de passe" in refusal(server, password="Eté-2026-€")
