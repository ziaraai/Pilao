"""« Envoi des e-mails » of a company (ADR-091): its own mailbox, tried with a real e-mail,
then its quotes, invoices and orders leave by it; never silently by Pilao's when it fails."""

from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core import crypto
from app.core.config import get_settings
from app.db.models import AuditLog, OrgMailbox
from app.integrations.mx import get_mx_lookup
from app.services.org_data import export_rows
from tests.api.crm_helpers import crm_company, new_client
from tests.api.test_crm_quotes import new_quote
from tests.api.test_exports import FakeConverter
from tests.api.test_price_right import colleague_of
from tests.conftest import FakeQueue, Outbox
from tests.smtp_server import PASSWORD, USER, MailServer, certificate

Factory = Callable[[], TestClient]


@pytest.fixture
def server(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[MailServer]:
    cert = certificate(tmp_path)
    monkeypatch.setenv("SSL_CERT_FILE", str(cert))
    monkeypatch.setattr(get_settings(), "company_mail_allow_private_hosts", True)
    with MailServer(cert, "ssl") as running:
        yield running


@pytest.fixture
def converter() -> FakeConverter:
    return FakeConverter()


@pytest.fixture
def c(make_client: Factory, outbox: Outbox, db: Session) -> TestClient:
    client = crm_company(make_client, outbox, db)
    outbox.sent.clear()
    return client


def given(server: MailServer, **changes: Any) -> dict[str, Any]:
    return {
        "address": USER,
        "sender_name": "Net Pro",
        "host": "localhost",
        "port": server.port,
        "security": "ssl",
        "username": USER,
        "password": PASSWORD,
        **changes,
    }


def test_the_server_is_guessed_from_the_address(c: TestClient) -> None:
    from app.main import app

    app.dependency_overrides[get_mx_lookup] = lambda: lambda domain: ["mx1.mail.ovh.net"]
    out = c.post("/mailbox/guess", json={"address": "contact@netpro.example"}).json()
    assert (out["provider"], out["host"], out["port"], out["security"]) == (
        "OVHcloud",
        "ssl0.ovh.net",
        465,
        "ssl",
    )
    app.dependency_overrides[get_mx_lookup] = lambda: lambda domain: [f"mail.{domain}"]
    own = c.post("/mailbox/guess", json={"address": "contact@netpro.example"}).json()
    assert own["provider"] is None and own["host"] == "mail.netpro.example"
    app.dependency_overrides[get_mx_lookup] = lambda: lambda domain: []
    none = c.post("/mailbox/guess", json={"address": "contact@netpro.example"}).json()
    assert none["provider"] is None and none["host"] == "" and "hébergeur" in none["help"]


def test_a_mailbox_is_tried_then_kept_encrypted(
    c: TestClient, server: MailServer, db: Session
) -> None:
    before = c.get("/mailbox").json()
    assert before["active"] is False and "via Pilao" in before["sender"]
    wrong = c.put("/mailbox", json=given(server, password="faux"))
    assert wrong.status_code == 422
    assert "identifiant ou le mot de passe" in wrong.json()["error"]["message"]
    assert db.scalars(select(OrgMailbox)).all() == []

    res = c.put("/mailbox", json=given(server))
    assert res.status_code == 200, res.text
    out = res.json()
    exported = export_rows(db, db.scalars(select(OrgMailbox.org_id)).one())["org_mailboxes"]
    assert exported[0]["address"] == USER and "secret" not in exported[0]
    assert out["active"] is True and out["sender"] == f"Net Pro <{USER}>"
    assert out["tried_to"] == "user1@example.fr" == server.received[-1]["To"]
    row = db.scalars(select(OrgMailbox)).one()
    assert PASSWORD not in row.secret and PASSWORD not in c.get("/mailbox").text
    assert crypto.decrypt(row.secret, f"org_mailbox:{row.org_id}") == PASSWORD
    # the name changes without the password; another server asks for it again
    assert c.put("/mailbox", json=given(server, password="", sender_name="Net Pro Lyon")).json()[
        "sender"
    ] == (f"Net Pro Lyon <{USER}>")
    moved = c.put("/mailbox", json=given(server, password="", username="autre@netpro.fr"))
    assert moved.status_code == 422 and "mot de passe" in moved.json()["error"]["message"]


def quote_sent(c: TestClient, queue: FakeQueue, converter: FakeConverter) -> Any:
    made = new_quote(c, new_client(c, "Résidence Les Tilleuls"))
    queue.drain_quotes(converter)
    draft = c.get(f"/crm/quotes/{made['id']}/email").json()
    json = {"to": "client@example.fr", "subject": draft["subject"], "message": draft["message"]}
    return draft, c.post(f"/crm/quotes/{made['id']}/send", json=json)


def test_the_quotes_leave_by_it(
    c: TestClient,
    server: MailServer,
    outbox: Outbox,
    queue: FakeQueue,
    converter: FakeConverter,
    db: Session,
) -> None:
    c.put("/mailbox", json=given(server))
    draft, res = quote_sent(c, queue, converter)
    assert res.status_code == 200, res.text
    assert draft["sender"] == f"Net Pro <{USER}>"
    message = server.received[-1]
    assert message["From"] == f"Net Pro <{USER}>" and message["Reply-To"] is None
    assert [p.get_filename() for p in message.iter_attachments()]
    assert "client@example.fr" in server.recipients and outbox.sent == []

    # its password changed elsewhere: nothing leaves, and the reason is told
    server.password = "changé"
    count = len(server.received)
    _, res = quote_sent(c, queue, converter)
    assert res.status_code == 503
    said = res.json()["error"]["message"]
    assert USER in said and "identifiant ou le mot de passe" in said and "Rien n'est parti" in said
    assert len(server.received) == count and outbox.sent == []
    assert "mot de passe" in c.get("/mailbox").json()["last_error"]

    # tried again from the settings: it works, the warning goes
    server.password = PASSWORD
    assert c.post("/mailbox/test").json() == {"ok": True, "to": "user1@example.fr", "error": None}
    assert c.get("/mailbox").json()["last_error"] is None

    # an address nobody has: told, and the mailbox itself is not to be corrected
    server.unknown.add("client@example.fr")
    _, res = quote_sent(c, queue, converter)
    assert "l'adresse du destinataire" in res.json()["error"]["message"]
    assert c.get("/mailbox").json()["last_error"] is None

    # back to Pilao's sending
    assert c.delete("/mailbox").status_code == 204
    assert db.scalars(select(OrgMailbox)).all() == []
    draft, res = quote_sent(c, queue, converter)
    assert res.status_code == 200 and "via Pilao" in draft["sender"]
    [left] = outbox.sent
    assert left.sender_name is not None and left.sender_name.endswith("via Pilao")
    assert left.reply_to is not None


@pytest.mark.parametrize(
    "changes",
    [
        {"address": "netpro"},
        {"host": "smtp exemple"},
        {"security": "none"},
        {"username": ""},
        {"sender_name": "Net\nPro"},
    ],
)
def test_what_cannot_be_is_refused(
    c: TestClient, server: MailServer, changes: dict[str, Any]
) -> None:
    assert c.put("/mailbox", json=given(server, **changes)).status_code == 422
    assert server.received == []


def test_never_our_own_network_nor_any_port(
    c: TestClient, server: MailServer, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(get_settings(), "company_mail_allow_private_hosts", False)
    port = c.put("/mailbox", json=given(server))
    assert port.status_code == 422 and "465" in port.json()["error"]["message"]
    inside = c.put("/mailbox", json=given(server, port=465))
    assert inside.status_code == 422
    assert "adresse publique" in inside.json()["error"]["message"]
    assert server.received == []


def test_not_tried_without_end(c: TestClient, server: MailServer, db: Session) -> None:
    for _ in range(10):
        assert c.put("/mailbox", json=given(server, password="faux")).status_code == 422
    assert c.put("/mailbox", json=given(server)).status_code == 429
    tries = db.scalars(select(AuditLog).where(AuditLog.entity == "org_mailbox")).all()
    assert len(tries) == 10 and "faux" not in str([t.meta for t in tries])


def test_only_an_administrator_sets_it(
    c: TestClient, server: MailServer, make_client: Factory, outbox: Outbox, db: Session
) -> None:
    c.put("/mailbox", json=given(server))
    other = colleague_of(c, make_client, outbox)
    seen = other.get("/mailbox").json()
    assert seen["active"] is True and seen["can_edit"] is False and seen["address"] == USER
    assert seen["host"] == "" and seen["username"] == ""  # what they do not need
    assert other.put("/mailbox", json=given(server)).status_code == 403
    assert other.delete("/mailbox").status_code == 403


def test_another_company_never_uses_it(
    c: TestClient, server: MailServer, make_client: Factory, outbox: Outbox, db: Session
) -> None:
    c.put("/mailbox", json=given(server))
    stranger = crm_company(make_client, outbox, db, 2)
    seen = stranger.get("/mailbox").json()
    assert seen["active"] is False and USER not in str(seen)
