"""« Envoi des e-mails » in the administration (ADR-091): the server tried with a real e-mail,
then kept; its value before the server's; the reason of a refusal."""

from collections.abc import Callable, Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.core import runtime
from app.core.config import get_settings
from app.core.email import SmtpMailer, get_mailer
from app.db.models import PlatformSetting
from tests.api.test_admin_accounts import ADMIN_EMAIL, admin, journal
from tests.smtp_server import PASSWORD, USER, MailServer, certificate

Factory = Callable[[], TestClient]
URL = "/admin/settings/smtp"


@pytest.fixture
def server(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[MailServer]:
    cert = certificate(tmp_path)
    monkeypatch.setenv("SSL_CERT_FILE", str(cert))
    monkeypatch.setattr(get_settings(), "smtp_host", "")
    with MailServer(cert) as running:
        yield running


def given(server: MailServer, code: str, **changes: object) -> dict[str, object]:
    return {
        "host": "localhost",
        "port": server.port,
        "security": "starttls",
        "user": USER,
        "password": PASSWORD,
        "sender_name": "Pilao",
        "sender_address": USER,
        "code": code,
        **changes,
    }


def test_nothing_set_says_so(
    make_client: Factory, db: Session, server: MailServer, monkeypatch: pytest.MonkeyPatch
) -> None:
    client, _, _ = admin(make_client, db)
    out = client.get("/admin/settings").json()["smtp"]
    assert out["source"] == "none" and out["host"] == ""
    monkeypatch.setattr(get_settings(), "smtp_host", "mail.pilao.pro")
    out = client.get("/admin/settings").json()["smtp"]
    assert (out["source"], out["host"], out["port"]) == ("server", "mail.pilao.pro", 587)
    assert out["sender"] == "Pilao <noreply@pilao.pro>"


def test_a_server_is_tried_then_kept_encrypted(
    make_client: Factory, db: Session, server: MailServer
) -> None:
    client, _, codes = admin(make_client, db)
    wrong = client.put(URL, json=given(server, codes[0], password="faux"))
    assert wrong.status_code == 422
    assert "identifiant ou le mot de passe" in wrong.json()["error"]["message"]
    assert db.get(PlatformSetting, "smtp.server") is None
    bad_code = client.put(URL, json=given(server, "000000"))
    assert bad_code.status_code == 400
    assert db.get(PlatformSetting, "smtp.server") is None

    res = client.put(URL, json=given(server, codes[1]))
    assert res.status_code == 200, res.text
    out = res.json()
    assert (out["source"], out["host"], out["sender"]) == ("admin", "localhost", f"Pilao <{USER}>")
    assert out["tried_to"] == ADMIN_EMAIL == server.received[-1]["To"]
    assert "essai" in str(server.received[-1]["Subject"]).lower()
    assert PASSWORD not in res.text and PASSWORD not in client.get("/admin/settings").text
    secret = db.get_one(PlatformSetting, "smtp.password").secret
    assert secret and PASSWORD not in secret
    assert runtime.secret("smtp.password") == PASSWORD
    assert len(journal(db, "smtp_changed")) == 1

    kept = get_mailer()  # every e-mail of Pilao now leaves by it
    assert isinstance(kept, SmtpMailer) and kept.sender == f"Pilao <{USER}>"


def test_the_password_kept_never_goes_to_another_server(
    make_client: Factory, db: Session, server: MailServer
) -> None:
    client, _, codes = admin(make_client, db)
    client.put(URL, json=given(server, codes[0]))
    renamed = client.put(URL, json=given(server, codes[1], password="", sender_name="Équipe Pilao"))
    assert renamed.status_code == 200, renamed.text  # the same server: the password kept
    assert renamed.json()["sender"] == f"Équipe Pilao <{USER}>"
    moved = client.put(URL, json=given(server, codes[2], password="", host="127.0.0.1"))
    assert moved.status_code == 422
    assert moved.json()["error"]["message"] == "Saisissez le mot de passe de ce serveur."


def test_try_and_go_back_to_the_server(
    make_client: Factory, db: Session, server: MailServer
) -> None:
    client, _, codes = admin(make_client, db)
    client.put(URL, json=given(server, codes[0]))
    assert client.post(f"{URL}/test").json() == {"ok": True, "to": ADMIN_EMAIL, "error": None}
    server.password = "changé ailleurs"
    down = client.post(f"{URL}/test").json()
    assert down["ok"] is False and "mot de passe" in down["error"]
    assert client.delete(URL).status_code == 204
    assert client.get("/admin/settings").json()["smtp"]["source"] == "none"
    assert db.get(PlatformSetting, "smtp.password") is None
    assert len(journal(db, "smtp_reset")) == 1


@pytest.mark.parametrize(
    "changes",
    [
        {"host": ""},
        {"host": "smtp exemple"},
        {"port": 0},
        {"security": "none"},
        {"sender_address": "pilao"},
    ],
)
def test_what_cannot_be_is_refused(
    make_client: Factory, db: Session, server: MailServer, changes: dict[str, object]
) -> None:
    client, _, codes = admin(make_client, db)
    assert client.put(URL, json=given(server, codes[0], **changes)).status_code == 422
    assert server.received == []
