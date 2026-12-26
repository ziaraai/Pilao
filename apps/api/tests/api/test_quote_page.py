"""The quote opened by its client from a link (ADR-093): read, signed, refused, asked about,
without account; and what closes the link."""

import io
import uuid
from collections.abc import Callable
from datetime import UTC, date, datetime, timedelta
from typing import Any

import pdfplumber
import pytest
from fastapi.testclient import TestClient
from reportlab.pdfgen.canvas import Canvas
from sqlalchemy import Connection, select
from sqlalchemy.orm import Session

from app.core.email import Email
from app.core.errors import ApiError
from app.db.models import AuditLog, File, Organization, Quote, QuoteLink, QuoteQuestion
from app.services import crm_quotes, quote_answers
from app.services.assistant import facts
from tests.api.crm_helpers import Factory, crm_company, new_client, public_client
from tests.api.test_crm_quotes import consultation_quote, lump, new_quote, stage
from tests.api.test_exports import FakeConverter
from tests.api.test_modules import set_modules
from tests.api.test_price_right import colleague_of
from tests.conftest import FakeQueue, MemoryStorage, Outbox, _new_session

SIGNED = [[[0.1, 0.5], [0.3, 0.2], [0.5, 0.8]], [[0.6, 0.5], [0.9, 0.4]]]
YES: dict[str, Any] = {"name": "Amélie Lefèvre", "agreed": True, "signature": SIGNED}
CLIENT = "syndic@tilleuls.example"


class RealPdf(FakeConverter):
    """A PDF one can open, with the client's box: it says the total it was made with."""

    def __init__(self) -> None:
        super().__init__()
        self.made = 0

    def convert(self, docx: bytes) -> bytes:
        super().convert(docx)
        self.made += 1
        out = io.BytesIO()
        c = Canvas(out)
        c.drawString(60, 700, f"Devis, version {self.made}")
        c.rect(306, 414, 247, 97)
        c.drawString(315, 497, "Le client")
        c.setFont("Helvetica", 8)
        c.drawString(315, 471, "manuscrite « Bon pour accord » :")
        c.save()
        return out.getvalue()


@pytest.fixture
def converter() -> RealPdf:
    return RealPdf()


@pytest.fixture
def c(make_client: Factory, outbox: Outbox, db: Session) -> TestClient:
    return crm_company(make_client, outbox, db)


@pytest.fixture
def phone(make_client: Factory) -> TestClient:
    return public_client(make_client)


@pytest.fixture
def sent(c: TestClient, queue: FakeQueue, converter: RealPdf, outbox: Outbox) -> "Sent":
    """A quote sent by e-mail to the client, the link read in the message."""
    client = new_client(c, "Résidence Les Tilleuls", email=CLIENT)
    quote = new_quote(c, client, lump(93_600), title="Vitres", deposit_bp=3000)
    queue.drain_quotes(converter)
    return Sent(quote["id"], quote["number"], mailed(c, quote["id"], outbox))


class Sent:
    def __init__(self, quote: str, number: str, token: str) -> None:
        self.id, self.number, self.token = quote, number, token
        self.page = f"/quote-page/{token}"


def mailed(c: TestClient, quote: str, outbox: Outbox) -> str:
    draft = c.get(f"/crm/quotes/{quote}/email").json()
    res = c.post(f"/crm/quotes/{quote}/send", json={**draft, "to": CLIENT})
    assert res.status_code == 200, res.text
    return token_in(outbox.sent[-1].body)


def token_in(text: str) -> str:
    return text.split("/d/")[1].split()[0]


def words(data: bytes) -> str:
    with pdfplumber.open(io.BytesIO(data)) as pdf:
        return "\n".join(p.extract_text() or "" for p in pdf.pages).replace("\xa0", " ")


# ---------- reading ------------------------------------------------------------------------


def test_the_client_reads_the_quote_without_account(phone: TestClient, sent: Sent) -> None:
    res = phone.get(sent.page)
    assert res.status_code == 200, res.text
    assert res.headers["cache-control"] == "private, no-store"
    assert res.headers["x-robots-tag"] == "noindex"
    page = res.json()
    assert page["state"] == "open" and page["pages"] == 1
    assert (page["number"], page["title"]) == (sent.number, "Vitres")
    assert page["client_name"] == "Résidence Les Tilleuls" and page["individual"] is False
    assert (page["total_ht_cents"], page["total_ttc_cents"]) == (93_600, 112_320)
    assert page["deposit_bp"] == 3000 and page["valid_until"]
    assert page["company"]["name"] == "Entreprise 1"
    assert page["company"]["email"] == "user1@example.fr"
    assert not any("cost" in key or "margin" in key for key in page)
    picture = phone.get(f"{sent.page}/pages/1")
    assert picture.headers["content-type"] == "image/webp" and picture.content
    assert phone.get(f"{sent.page}/pages/2").status_code == 404
    pdf = phone.get(f"{sent.page}/pdf")
    assert pdf.headers["content-type"] == "application/pdf"
    assert sent.number in pdf.headers["content-disposition"]
    assert "version 1" in words(pdf.content)
    assert phone.get(f"{sent.page}/logo").status_code == 404  # none


def test_an_unknown_or_closed_company_answers_the_same(
    phone: TestClient, sent: Sent, db: Session
) -> None:
    unknown = phone.get("/quote-page/nothing-of-the-kind")
    assert unknown.status_code == 404 and unknown.json()["error"]["code"] == "link_closed"
    set_modules(db, "user1@example.fr", ["reponse"])
    assert phone.get(sent.page).json() == unknown.json()
    set_modules(db, "user1@example.fr", ["reponse", "crm"])
    assert phone.get(sent.page).status_code == 200
    org = db.scalars(select(Organization)).one()
    org.suspended_at = datetime.now(UTC)
    db.commit()
    assert phone.post(f"{sent.page}/accept", json=YES).json() == unknown.json()


def test_the_same_link_while_the_quote_does_not_change(
    c: TestClient, sent: Sent, outbox: Outbox, db: Session
) -> None:
    assert mailed(c, sent.id, outbox) == sent.token
    assert token_in(c.post(f"/crm/quotes/{sent.id}/link").json()["url"]) == sent.token
    link = db.scalars(select(QuoteLink)).one()
    assert sent.token not in (link.token_hash, link.secret)  # never written as it is


# ---------- signing ------------------------------------------------------------------------


def test_accepted_and_signed(
    c: TestClient,
    phone: TestClient,
    sent: Sent,
    queue: FakeQueue,
    outbox: Outbox,
    db: Session,
    storage: MemoryStorage,
) -> None:
    before = len(outbox.sent)
    res = phone.post(
        f"{sent.page}/accept",
        json={**YES, "role": "Gérante"},
        headers={"user-agent": "Mozilla/5.0 (iPhone) Safari/604.1"},
    )
    assert res.status_code == 200, res.text
    assert (res.json()["state"], res.json()["signer_name"]) == ("accepted", "Amélie Lefèvre")
    again = phone.post(f"{sent.page}/accept", json=YES)  # pressed twice
    assert again.status_code == 200 and len(queue.pending_answers) == 1
    quote = c.get(f"/crm/quotes/{sent.id}").json()
    assert quote["stage"] == "accepted" and quote["decided_at"]
    assert quote["client"]["link"] == quote["client"]["answer"] == "accepted"
    assert quote["client"]["signer_role"] == "Gérante" and quote["client"]["this_version"]
    log = db.scalars(select(AuditLog).where(AuditLog.action == "accept")).one()
    assert log.user_id is None and log.meta["by"] == "Amélie Lefèvre"

    queue.drain_answers()
    to_client, to_company = outbox.sent[before:]
    assert (to_client.to, to_client.reply_to) == (CLIENT, "user1@example.fr")
    assert to_company.to == "user1@example.fr"
    assert "Amélie Lefèvre (Gérante) a accepté et signé en ligne" in to_company.body
    assert "d'un montant de" in to_company.body and "123,20" in to_company.body
    assert f"Le client a reçu la sienne à {CLIENT}" in to_company.body
    for mail in (to_client, to_company):
        assert [a.filename for a in mail.attachments] == [f"Devis {sent.number} signé.pdf"]
    signed = words(to_client.attachments[0].content)
    for said in ("version 1", "Accord du client", "Amélie Lefèvre", "Safari, iPhone"):
        assert said in signed, said

    page = phone.get(sent.page).json()
    assert page["signed_copy"] and page["pages"] == 2
    assert "Accord du client" in words(phone.get(f"{sent.page}/pdf").content)
    answer = c.get(f"/crm/quotes/{sent.id}").json()["client"]
    assert answer["copy_sent_to"] == CLIENT
    assert c.get(f"/files/{answer['signed_file_id']}").status_code == 200
    queue.pending_answers.append(("answer", db.scalars(select(QuoteLink.id)).one()))
    queue.drain_answers()  # told once
    assert len(outbox.sent) == before + 2


@pytest.mark.parametrize(
    "wrong",
    [
        {"agreed": False},
        {"name": " "},
        {"signature": []},
        {"signature": [[[0.5, 0.5]]]},
        {"signature": [[[0.1, 0.5], [2.5, 0.5]]]},
    ],
)
def test_nothing_is_signed_without_a_name_a_box_and_a_signature(
    phone: TestClient, sent: Sent, wrong: dict[str, Any]
) -> None:
    assert phone.post(f"{sent.page}/accept", json={**YES, **wrong}).status_code == 422
    assert phone.get(sent.page).json()["state"] == "open"


def test_a_mail_server_down_loses_nothing(
    phone: TestClient,
    sent: Sent,
    queue: FakeQueue,
    outbox: Outbox,
    db: Session,
    conn: Connection,
    storage: MemoryStorage,
) -> None:
    class Down:
        def send(self, message: Email) -> None:
            raise OSError("down")

    queue.down = True
    assert phone.post(f"{sent.page}/accept", json=YES).status_code == 200  # saved, not told
    queue.down = False
    link = db.scalars(select(QuoteLink)).one()
    queue.pending_answers.append(("answer", link.id))
    queue.drain_answers(Down())
    db.expire_all()
    assert link.told_at is None and link.signed_file_id is not None
    kept, before = link.signed_file_id, len(outbox.sent)
    now = datetime.now(UTC)
    with _new_session(conn) as other:  # the worker's: every company
        assert quote_answers.sweep(other, outbox, storage, now) == 0  # the worker had no time yet
        assert quote_answers.sweep(other, outbox, storage, now + timedelta(minutes=6)) == 1
    db.expire_all()
    assert link.told_at is not None and link.signed_file_id == kept
    assert [m.to for m in outbox.sent[before:]] == [CLIENT, "user1@example.fr"]


# ---------- what closes the link -----------------------------------------------------------


def test_a_quote_changed_after_it_was_sent_is_not_signed(
    c: TestClient,
    phone: TestClient,
    sent: Sent,
    queue: FakeQueue,
    converter: RealPdf,
    outbox: Outbox,
) -> None:
    quote = c.get(f"/crm/quotes/{sent.id}").json()
    change = {"client_id": quote["client_id"], "title": "Vitres", "lines": [lump(120_000)]}
    assert c.put(f"/crm/quotes/{sent.id}", json=change).status_code == 200
    for _ in range(2):  # while its files are made, then after
        assert phone.get(sent.page).json()["state"] == "changed"
        assert phone.get(f"{sent.page}/pdf").status_code == 404
        res = phone.post(f"{sent.page}/accept", json=YES)
        assert (res.status_code, res.json()["error"]["code"]) == (409, "quote_changed")
        queue.drain_quotes(converter)
    assert c.get(f"/crm/quotes/{sent.id}").json()["client"]["link"] == "changed"
    new = mailed(c, sent.id, outbox)
    assert new != sent.token
    assert phone.get(f"/quote-page/{new}").json()["total_ht_cents"] == 120_000
    assert phone.get(sent.page).json()["state"] == "changed"


def test_taken_back_lost_or_too_old(
    c: TestClient, phone: TestClient, sent: Sent, outbox: Outbox, db: Session
) -> None:
    link = db.scalars(select(QuoteLink)).one()
    link.shown = {**link.shown, "valid_until": (date.today() - timedelta(days=2)).isoformat()}
    db.commit()
    assert phone.get(sent.page).json()["state"] == "expired"
    assert phone.post(f"{sent.page}/accept", json=YES).json()["error"]["code"] == "quote_expired"
    link.shown = {**link.shown, "valid_until": (date.today() + timedelta(days=9)).isoformat()}
    db.commit()
    stage(c, sent.id, "lost", "price")
    assert phone.get(sent.page).json()["state"] == "changed"
    assert c.post(f"/crm/quotes/{sent.id}/link").status_code == 409
    stage(c, sent.id, "draft")
    assert phone.get(sent.page).json()["state"] == "changed"
    assert mailed(c, sent.id, outbox) != sent.token
    assert phone.get(sent.page).json()["state"] == "changed"  # closed for good


def test_a_signed_quote_is_not_changed(
    c: TestClient,
    phone: TestClient,
    sent: Sent,
    queue: FakeQueue,
    db: Session,
    storage: MemoryStorage,
) -> None:
    phone.post(f"{sent.page}/accept", json=YES)
    queue.drain_answers()
    quote = c.get(f"/crm/quotes/{sent.id}").json()
    change = {"client_id": quote["client_id"], "title": "Vitres", "lines": [lump(1)]}
    res = c.put(f"/crm/quotes/{sent.id}", json=change)
    assert (res.status_code, res.json()["error"]["code"]) == (409, "signed")
    assert stage(c, sent.id, "sent").json()["error"]["code"] == "signed"
    assert stage(c, sent.id, "accepted").json()["decided_at"] == quote["decided_at"]
    copy = c.post(f"/crm/quotes/{sent.id}/copy", json={"client_id": quote["client_id"]})
    assert copy.status_code == 201
    assert stage(c, sent.id, "draft").status_code == 200  # taken back on purpose
    answer = c.get(f"/crm/quotes/{sent.id}").json()["client"]
    assert answer["answer"] == "accepted" and answer["this_version"] is False
    kept = db.get_one(File, uuid.UUID(answer["signed_file_id"]))
    assert "Accord du client" in words(phone.get(f"{sent.page}/pdf").content)
    assert c.put(f"/crm/quotes/{sent.id}", json=change).status_code == 200
    key = kept.storage_key
    assert c.delete(f"/files/{kept.id}").status_code == 409  # goes with the quote only
    queue.pending_quotes.clear()
    db.get_one(Quote, uuid.UUID(sent.id)).status = "ready"
    db.commit()
    assert c.delete(f"/crm/quotes/{sent.id}").status_code == 204
    assert key not in storage.objects
    assert phone.get(sent.page).status_code == 404


def test_the_prices_of_a_dossier_that_moved_close_the_link(
    c: TestClient,
    phone: TestClient,
    queue: FakeQueue,
    converter: RealPdf,
    outbox: Outbox,
    db: Session,
) -> None:
    bid = consultation_quote(c, queue, converter, "Bâtisseurs du Rhône")
    quote = c.get("/crm/quotes").json()["items"][0]
    page = f"/quote-page/{mailed(c, quote['id'], outbox)}"
    assert phone.get(page).json()["state"] == "open"
    db.get_one(Quote, uuid.UUID(quote["id"])).priced_hash = "autre"
    db.commit()
    assert c.get(f"/bids/{bid}/quote").json()["quote"]["stale"]
    assert phone.post(f"{page}/accept", json=YES).json()["error"]["code"] == "quote_changed"


# ---------- refusing, asking ---------------------------------------------------------------


def test_refused_with_its_reason(
    c: TestClient, phone: TestClient, sent: Sent, queue: FakeQueue, outbox: Outbox
) -> None:
    no = {"reason": "price", "comment": "Trop cher de 200 €."}
    assert phone.post(f"{sent.page}/refuse", json=no).json()["state"] == "refused"
    assert phone.post(f"{sent.page}/refuse", json=no).status_code == 200
    assert phone.post(f"{sent.page}/accept", json=YES).json()["error"]["code"] == "quote_refused"
    quote = c.get(f"/crm/quotes/{sent.id}").json()
    assert (quote["stage"], quote["lost_reason"]) == ("lost", "price")
    assert quote["client"]["comment"] == "Trop cher de 200 €."
    before = len(outbox.sent)
    queue.drain_answers()
    (mail,) = outbox.sent[before:]
    assert mail.to == "user1@example.fr" and not mail.attachments
    assert "Raison donnée : le prix" in mail.body and "Trop cher de 200 €." in mail.body
    stage(c, sent.id, "sent")  # the company convinced them: the same page is not signed any more
    again = mailed(c, sent.id, outbox)
    assert again != sent.token
    assert phone.get(f"/quote-page/{again}").json()["state"] == "open"


def test_an_accepted_quote_is_not_refused(c: TestClient, phone: TestClient, sent: Sent) -> None:
    stage(c, sent.id, "accepted")  # said by phone: it can still be signed, not refused
    assert phone.get(sent.page).json()["state"] == "open"
    res = phone.post(f"{sent.page}/refuse", json={})
    assert (res.status_code, res.json()["error"]["code"]) == (409, "quote_accepted")
    assert phone.post(f"{sent.page}/accept", json=YES).status_code == 200


def test_a_question(
    c: TestClient, phone: TestClient, sent: Sent, queue: FakeQueue, outbox: Outbox, db: Session
) -> None:
    ask = {"text": "Les vitres du 3e sont-elles comprises ?", "reply_to": "06 12 34 56 78"}
    res = phone.post(f"{sent.page}/questions", json=ask)
    assert res.status_code == 201 and res.json()["state"] == "open"
    assert [q["text"] for q in res.json()["questions"]] == [ask["text"]]
    before = len(outbox.sent)
    queue.drain_answers()
    (mail,) = outbox.sent[before:]
    assert mail.to == "user1@example.fr" and mail.reply_to == CLIENT
    assert ask["text"] in mail.body and "06 12 34 56 78" in mail.body
    (todo,) = [t for t in c.get("/crm/dashboard").json()["todo"] if t["kind"].startswith("quote")]
    assert todo["kind"] == "quote_question" and ask["text"] in todo["detail"]
    (asked,) = c.get(f"/crm/quotes/{sent.id}").json()["client"]["questions"]
    done = c.post(f"/crm/quotes/{sent.id}/questions/{asked['id']}/answered")
    assert done.json()["client"]["questions"][0]["answered_at"]
    assert not [t for t in c.get("/crm/dashboard").json()["todo"] if t["kind"] == "quote_question"]
    link = db.scalars(select(QuoteLink)).one()
    db.add_all(
        QuoteQuestion(org_id=link.org_id, link_id=link.id, quote_id=link.quote_id, text="?")
        for _ in range(19)
    )
    db.commit()
    res = phone.post(f"{sent.page}/questions", json=ask)
    assert res.json()["error"]["code"] == "too_many_questions"


def test_the_answer_waits_in_the_dashboard_until_the_quote_is_opened(
    c: TestClient, phone: TestClient, sent: Sent
) -> None:
    def todo() -> list[tuple[str, str]]:
        lines = c.get("/crm/dashboard").json()["todo"]
        return [(t["kind"], t["href"]) for t in lines if t["kind"].startswith("quote_")]

    phone.post(f"{sent.page}/accept", json=YES)
    assert todo() == [("quote_accepted", f"/crm/devis/{sent.id}")]
    assert c.post(f"/crm/quotes/{sent.id}/seen").status_code == 204
    assert todo() == []


# ---------- the company's side -------------------------------------------------------------


def test_a_link_to_give_by_message(
    c: TestClient, phone: TestClient, queue: FakeQueue, converter: RealPdf
) -> None:
    quote = new_quote(c, new_client(c, "Dupont", kind="individual"), lump(10_000))
    assert c.post(f"/crm/quotes/{quote['id']}/link").json()["error"]["code"] == "not_ready"
    queue.drain_quotes(converter)
    assert c.get(f"/crm/quotes/{quote['id']}").json()["client"] is None
    url = c.post(f"/crm/quotes/{quote['id']}/link").json()["url"]
    assert url.startswith("http") and "/d/" in url
    after = c.get(f"/crm/quotes/{quote['id']}").json()
    assert (after["stage"], after["client"]["link"]) == ("sent", "open")
    page = phone.get(f"/quote-page/{token_in(url)}").json()
    assert page["individual"] is True
    phone.post(f"/quote-page/{token_in(url)}/accept", json=YES)
    queue.drain_answers()  # no e-mail address: the client takes the copy from the page
    client = c.get(f"/crm/quotes/{quote['id']}").json()["client"]
    assert client["signed_file_id"] and client["copy_sent_to"] is None


def test_no_link_leaves_when_its_mark_is_taken_off(
    c: TestClient, queue: FakeQueue, converter: RealPdf, outbox: Outbox, db: Session
) -> None:
    quote = new_quote(c, new_client(c, "Dupont"), lump(10_000))
    queue.drain_quotes(converter)
    mail = {"to": CLIENT, "subject": "Devis", "message": "Bonjour, voici le devis."}
    assert c.post(f"/crm/quotes/{quote['id']}/send", json=mail).status_code == 200
    assert outbox.sent[-1].body == "Bonjour, voici le devis."
    assert db.scalars(select(QuoteLink)).all() == []


def test_strange_characters_break_nothing(
    c: TestClient, phone: TestClient, sent: Sent, queue: FakeQueue, outbox: Outbox
) -> None:
    ask = {"text": "Bonjour\x00,\r\nquand ?", "reply_to": "a@exemple.fr\nBcc: b@exemple.fr"}
    assert phone.post(f"{sent.page}/questions", json=ask).status_code == 201
    name = {**YES, "name": "Amélie\n Lefèvre\x00"}
    assert phone.post(f"{sent.page}/accept", json=name).json()["signer_name"] == "Amélie Lefèvre"
    assert phone.post(f"{sent.page}/accept", json={**YES, "name": "\x00 \n"}).status_code == 422
    kept = c.get(f"/crm/quotes/{sent.id}").json()["client"]["questions"][0]
    assert kept["text"] == "Bonjour,\nquand ?"
    assert kept["reply_to"] == "a@exemple.fr Bcc: b@exemple.fr"


def test_an_old_quote_is_not_offered_to_be_signed(c: TestClient, sent: Sent, db: Session) -> None:
    said = c.get(f"/crm/quotes/{sent.id}/email").json()["message"]
    assert "l'accepter et le signer en ligne" in said and "[lien du devis]" in said
    quote = db.get_one(Quote, uuid.UUID(sent.id))
    quote.issued_on = date.today() - timedelta(days=400)
    db.commit()
    said = c.get(f"/crm/quotes/{sent.id}/email").json()["message"]
    assert "en ligne" not in said and "[lien du devis]" not in said


def test_an_e_mail_that_does_not_leave_makes_no_link(
    c: TestClient,
    queue: FakeQueue,
    converter: RealPdf,
    outbox: Outbox,
    db: Session,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def down(_: Email) -> None:
        raise ApiError(503, "email_unavailable", "Réessayez.")

    quote = new_quote(c, new_client(c, "Dupont", email=CLIENT), lump(10_000))
    queue.drain_quotes(converter)
    draft = c.get(f"/crm/quotes/{quote['id']}/email").json()
    monkeypatch.setattr(outbox, "send", down)
    assert c.post(f"/crm/quotes/{quote['id']}/send", json=draft).status_code == 503
    assert db.scalars(select(QuoteLink)).all() == []
    assert c.get(f"/crm/quotes/{quote['id']}").json()["stage"] == "draft"


def test_the_assistant_knows_the_answer(
    c: TestClient, phone: TestClient, sent: Sent, db: Session
) -> None:
    phone.post(f"{sent.page}/questions", json={"text": "Quand commencez-vous ?"})
    known = facts.quote_facts(crm_quotes.one_quote(db, uuid.UUID(sent.id)))
    assert known["questions_du_client"] == ["Quand commencez-vous ?"]
    assert "reponse_en_ligne" not in known
    phone.post(f"{sent.page}/accept", json=YES)
    db.expire_all()
    known = facts.quote_facts(crm_quotes.one_quote(db, uuid.UUID(sent.id)))
    assert known["reponse_en_ligne"].startswith("signé par Amélie Lefèvre le ")


def test_only_the_company_and_only_with_the_prices(
    c: TestClient,
    make_client: Factory,
    outbox: Outbox,
    db: Session,
    phone: TestClient,
    sent: Sent,
    queue: FakeQueue,
) -> None:
    phone.post(f"{sent.page}/questions", json={"text": "Quand ?"})
    phone.post(f"{sent.page}/accept", json=YES)
    queue.drain_answers()
    client = c.get(f"/crm/quotes/{sent.id}").json()["client"]
    asked, signed = client["questions"][0]["id"], client["signed_file_id"]
    calls: list[Callable[[TestClient], Any]] = [
        lambda who: who.post(f"/crm/quotes/{sent.id}/link"),
        lambda who: who.post(f"/crm/quotes/{sent.id}/questions/{asked}/answered"),
        lambda who: who.get(f"/files/{signed}"),
    ]
    other = crm_company(make_client, outbox, db, 2)
    assert [call(other).status_code for call in calls] == [404] * 3
    other.post(f"/crm/quotes/{sent.id}/seen")
    assert db.scalars(select(QuoteLink.seen_at)).one() is None
    blind = colleague_of(c, make_client, outbox, sees_prices=False)
    assert all(call(blind).status_code in (403, 404) for call in calls)
