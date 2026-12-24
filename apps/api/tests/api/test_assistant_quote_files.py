"""A quote given to the assistant as a file or a photo (ADR-081): « enregistre ce devis et
envoie-le au client ». Saved without a question only when everything holds; nothing leaves
without the person's yes."""

import json
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.ai import llm
from app.core.config import get_settings
from app.core.errors import ApiError
from app.db.models import AssistantEntry, CrmClient, Quote, QuoteImport
from app.services.assistant import sending
from app.services.assistant.quote_files import NO_FILE
from app.services.assistant.talk import resume
from app.services.stale_works import sweep_stale_works
from tests.api.crm_helpers import Factory, crm_company, new_client
from tests.api.test_assistant_sending import mails
from tests.api.test_assistant_tools import ALL
from tests.api.test_crm_quotes import lump, new_quote
from tests.api.test_exports import FakeConverter
from tests.api.test_price_right import colleague_of
from tests.api.test_pricing import credits_left
from tests.api.test_quote_imports import READ, deposit, excel, photo
from tests.conftest import FakeQueue, Outbox

ORDER = "enregistre ce devis et envoie-le au client"


class Models:
    """The one that reads the file, and the one that talks."""

    def __init__(self) -> None:
        self.reads: dict[str, Any] = READ
        self.steps: list[dict[str, Any]] = []
        self.given: list[str] = []
        self.down = False

    def __call__(self, model: str, messages: list[dict[str, Any]], *_: Any, **__: Any) -> Any:
        if model == "test/vision":
            if self.down:
                raise llm.LlmProviderError("down")
            return json.dumps(self.reads), 900, 300, 0.002
        self.given.append("\n".join(str(m["content"]) for m in messages))
        return json.dumps(self.steps.pop(0), ensure_ascii=False), 100, 20, 0.001


@pytest.fixture
def models(monkeypatch: pytest.MonkeyPatch) -> Models:
    fake = Models()
    monkeypatch.setattr(llm, "_call_provider", fake)
    monkeypatch.setattr(get_settings(), "llm_model_vision", "test/vision")
    monkeypatch.setattr(get_settings(), "llm_model_generation", "test/assistant")
    return fake


@pytest.fixture
def c(make_client: Factory, outbox: Outbox, db: Session) -> TestClient:
    return crm_company(make_client, outbox, db, modules=ALL)


def give(c: TestClient, *files: tuple[str, bytes]) -> str:
    res = deposit(c, *(files or (("Devis tilleuls.xlsx", excel()),)))
    assert res.status_code == 201, res.text
    return str(res.json()["id"])


def order(**args: Any) -> dict[str, Any]:
    return {"tool": "import_quote", "args": args, "last": True}


def say(c: TestClient, text: str, talk: str | None = None, *files: str) -> dict[str, Any]:
    body = {"text": text, "conversation_id": talk, "files": list(files)}
    res = c.post("/assistant/messages", json=body)
    assert res.status_code == 200, res.text
    return dict(res.json())


def told(c: TestClient, talk: str) -> dict[str, Any]:
    """The last thing written in the conversation."""
    return dict(c.get(f"/assistant/conversations/{talk}").json()["entries"][-1])


def quotes_of(db: Session) -> list[Quote]:
    db.expire_all()
    return list(db.scalars(select(Quote)))


def given_and_read(
    c: TestClient, models: Models, queue: FakeQueue, *files: tuple[str, bytes], **args: Any
) -> tuple[str, dict[str, Any]]:
    """The file given with an order, then read: the conversation, and what Pilao says."""
    models.steps.append(order(**args))
    talk = say(c, ORDER, None, give(c, *files))["conversation_id"]
    queue.drain_quote_imports()
    return talk, told(c, talk)


# ---------- the whole way ------------------------------------------------------------------


def test_register_this_quote_and_send_it(
    c: TestClient, models: Models, queue: FakeQueue, outbox: Outbox, db: Session
) -> None:
    before = credits_left(c)
    file = give(c)
    models.steps = [order(save=True, send=True)]
    out = say(c, ORDER, None, file)
    assert out["text"] == "Je lis « Devis tilleuls.xlsx » : je vous dis ici ce que j'y trouve."
    assert out["pending"]
    assert "« Devis tilleuls.xlsx », référence r-" in models.given[0]
    talk = out["conversation_id"]
    asked = c.get(f"/assistant/conversations/{talk}").json()["entries"][0]
    assert [(k["kind"], k["title"]) for k in asked["cards"]] == [("import", "Devis tilleuls.xlsx")]

    queue.drain_quote_imports()  # everything is written in it: saved, the e-mail asked about
    said = told(c, talk)
    assert (
        "Le devis EG-2025-041 de Syndic Les Tilleuls (430,00 € HT) est enregistré" in said["text"]
    )
    assert "contact@tilleuls.fr" in said["text"] and said["text"].endswith("?")
    assert "plus valable depuis le 11 avril 2025" in said["text"]  # an old quote: said before
    [quote] = quotes_of(db)
    assert (quote.custom_number, quote.stage, quote.by_assistant) == ("EG-2025-041", "draft", True)
    assert db.scalars(select(CrmClient.kind)).all() == ["company"]
    assert mails(outbox) == []

    models.steps = [{"answer": "C'est envoyé."}]
    say(c, "oui", talk)
    queue.drain_quotes(FakeConverter())
    [mail] = mails(outbox)
    assert mail.to == "contact@tilleuls.fr"
    assert "valable jusqu'au" not in mail.body  # that day is gone
    assert quotes_of(db)[0].stage == "sent"
    assert credits_left(c) == before - 1


def test_a_yes_sends_once(
    c: TestClient, models: Models, queue: FakeQueue, outbox: Outbox, db: Session
) -> None:
    talk, _ = given_and_read(c, models, queue, save=True, send=True)
    models.steps = [{"answer": "C'est parti."}, order()]
    say(c, "oui", talk)
    queue.drain_quotes(FakeConverter())
    assert len(mails(outbox)) == 1
    again = say(c, "montre-moi ce devis", talk)  # what was asked before is done: not asked again
    assert "déjà enregistré" in again["text"] and len(mails(outbox)) == 1


def test_only_given_it_is_read_and_asked_about(
    c: TestClient, models: Models, queue: FakeQueue, db: Session
) -> None:
    """« Lis ce devis », whatever the model does of it."""
    models.steps = [{"answer": "Bonjour."}]
    out = say(c, "Lis ce devis.", None, give(c))
    assert "Je lis « Devis tilleuls.xlsx »" in out["text"] and out["pending"]
    queue.drain_quote_imports()
    said = told(c, out["conversation_id"])
    assert said["text"] == (
        "J'ai lu le devis EG-2025-041 du 12 mars 2025 pour Syndic Les Tilleuls (nouveau client) : "
        "« Nettoyage des parties communes », 2 lignes, 430,00 € HT. Je l'enregistre ?"
    )
    assert quotes_of(db) == []
    assert said["cards"][0]["href"].startswith("/crm/devis/importer/")
    models.steps = [{"answer": "Le devis est enregistré."}]
    saved = say(c, "oui", out["conversation_id"])
    [quote] = quotes_of(db)
    assert saved["open"] == f"/crm/devis/{quote.id}" and saved["changed"]


# ---------- a doubt is asked ---------------------------------------------------------------


def test_a_photo_is_always_confirmed(
    c: TestClient, models: Models, queue: FakeQueue, outbox: Outbox, db: Session
) -> None:
    models.steps = [order(save=True, send=True)]
    first = give(c, ("a.jpg", photo()), ("b.jpg", photo("blue")))
    talk = say(c, ORDER, None, first)["conversation_id"]
    queue.drain_quote_imports()
    text = told(c, talk)["text"]
    assert "lu sur une photo" in text
    assert "Je l'enregistre et je l'envoie à contact@tilleuls.fr (il n'est plus valable" in text
    assert quotes_of(db) == []
    models.steps = [{"answer": "C'est fait."}]
    say(c, "oui", talk)  # one yes for both
    queue.drain_quotes(FakeConverter())
    assert len(quotes_of(db)) == 1 and [m.to for m in mails(outbox)] == ["contact@tilleuls.fr"]


def test_what_the_file_does_not_say_is_asked(
    c: TestClient, models: Models, queue: FakeQueue, db: Session
) -> None:
    models.reads = {**READ, "issued_on": None, "client": {**READ["client"], "name": None}}
    talk, said = given_and_read(c, models, queue, save=True)
    assert "à qui il est destiné ni sa date" in said["text"]
    models.steps = [order(client="Régie Martin", issued_on="2025-03-12")]
    say(c, "c'est pour Régie Martin, le 12 mars 2025", talk)  # the first order still holds
    [quote] = quotes_of(db)
    assert quote.dated_on is not None and quote.dated_on.isoformat() == "2025-03-12"
    assert db.get_one(CrmClient, quote.client_id).name == "Régie Martin"


def test_an_amount_that_does_not_hold_is_never_saved_here(
    c: TestClient, models: Models, queue: FakeQueue, db: Session
) -> None:
    models.reads = {**READ, "total_ht": 999, "total_ttc": None}
    talk, said = given_and_read(c, models, queue, save=True)
    assert "430,00 €" in said["text"] and "999,00 €" in said["text"]
    assert "Ouvrez la relecture" in said["text"]
    assert said["cards"][0]["href"].startswith("/crm/devis/importer/")
    models.steps = [order(save=True)]
    say(c, "oui, enregistre quand même", talk)
    assert quotes_of(db) == []


def test_a_client_known_is_not_made_twice(
    c: TestClient, models: Models, queue: FakeQueue, db: Session
) -> None:
    known = new_client(c, "Syndic Les Tilleuls")
    given_and_read(c, models, queue, save=True)
    assert [str(q.client_id) for q in quotes_of(db)] == [known]
    client = db.get_one(CrmClient, uuid.UUID(known))
    assert client.email == "contact@tilleuls.fr"  # its record is completed, never overwritten


def test_a_close_name_is_asked(
    c: TestClient, models: Models, queue: FakeQueue, db: Session
) -> None:
    new_client(c, "Syndic Les Tilleuls Bellecour")
    talk, said = given_and_read(c, models, queue, save=True)
    assert "Syndic Les Tilleuls Bellecour est déjà dans vos clients" in said["text"]
    assert quotes_of(db) == []
    models.steps = [order(another=True)]
    say(c, "non, c'est un nouveau client", talk)
    assert len(quotes_of(db)) == 1
    names = set(db.scalars(select(CrmClient.name)))
    assert names == {"Syndic Les Tilleuls", "Syndic Les Tilleuls Bellecour"}


def test_the_client_said_wins_over_the_one_written(
    c: TestClient, models: Models, queue: FakeQueue, db: Session
) -> None:
    dupont = new_client(c, "Dupont SA")
    given_and_read(c, models, queue, save=True, client="Dupont")
    assert [str(q.client_id) for q in quotes_of(db)] == [dupont]
    # the address on the quote is not Dupont's
    assert db.get_one(CrmClient, uuid.UUID(dupont)).email is None


def test_a_number_already_taken_is_told(
    c: TestClient, models: Models, queue: FakeQueue, db: Session
) -> None:
    given_and_read(c, models, queue, save=True)
    talk, said = given_and_read(c, models, queue, save=True)  # the same file again
    assert "déjà un devis EG-2025-041" in said["text"] and "avec un numéro de Pilao" in said["text"]
    assert len(quotes_of(db)) == 1
    models.steps = [{"answer": "C'est enregistré."}]
    say(c, "oui", talk)
    assert sorted(q.custom_number or "" for q in quotes_of(db)) == ["", "EG-2025-041"]


def test_a_siret_that_is_not_one_is_left_out(
    c: TestClient, models: Models, queue: FakeQueue, db: Session
) -> None:
    models.reads = {**READ, "client": {**READ["client"], "siret": "12345678900011"}}
    talk, said = given_and_read(c, models, queue, ("a.jpg", photo()), save=True)
    assert "Je l'enregistre ?" in said["text"]
    models.steps = [{"answer": "C'est fait."}]
    say(c, "oui", talk)
    assert db.scalars(select(CrmClient.siret)).all() == [None]


# ---------- when it goes wrong -------------------------------------------------------------


def test_a_reading_that_failed_is_told_and_tried_again(
    c: TestClient, models: Models, queue: FakeQueue, db: Session
) -> None:
    before = credits_left(c)
    models.down = True
    talk, said = given_and_read(c, models, queue, save=True)
    assert "Je n'ai pas pu lire « Devis tilleuls.xlsx »" in said["text"]
    assert "Je recommence (1 crédit) ?" in said["text"]
    assert credits_left(c) == before  # given back
    models.down = False
    models.steps = [{"answer": "C'est relancé."}]
    assert say(c, "oui", talk)["pending"]
    queue.drain_quote_imports()  # and « enregistre » still holds
    assert "est enregistré" in told(c, talk)["text"] and len(quotes_of(db)) == 1


def test_the_e_mail_that_does_not_leave_does_not_undo_the_quote(
    c: TestClient, models: Models, queue: FakeQueue, db: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    models.steps = [order(save=True, send=True)]
    talk = say(c, ORDER, None, give(c, ("a.jpg", photo())))["conversation_id"]
    queue.drain_quote_imports()

    def down(*_: Any) -> Any:
        raise ApiError(503, "mail_down", "L'e-mail ne part pas : réessayez.")

    monkeypatch.setattr(sending, "send_quote", down)
    models.steps = [{"answer": "Le devis est enregistré, mais l'e-mail n'est pas parti."}]
    say(c, "oui", talk)
    assert len(quotes_of(db)) == 1
    assert "est enregistré" in models.given[-1] and "ne part pas" in models.given[-1]


def test_a_reading_left_for_dead_is_told(
    c: TestClient, models: Models, queue: FakeQueue, db: Session
) -> None:
    models.steps = [order(save=True)]
    talk = say(c, ORDER, None, give(c))["conversation_id"]
    db.execute(update(QuoteImport).values(updated_at=datetime.now(UTC) - timedelta(minutes=20)))
    db.commit()
    sweep_stale_works(db, queue)
    db.commit()
    assert "interrompue" in told(c, talk)["text"]


def test_a_file_thrown_away(c: TestClient, models: Models, queue: FakeQueue, db: Session) -> None:
    talk, _ = given_and_read(c, models, queue)
    models.steps = [order(drop=True)]
    assert "Je supprime" in say(c, "laisse tomber, supprime-le", talk)["text"]
    models.steps = [{"answer": "C'est supprimé."}]
    say(c, "oui", talk)
    db.expire_all()
    assert db.scalars(select(QuoteImport)).all() == []
    first = c.get(f"/assistant/conversations/{talk}").json()["entries"][0]
    assert first["cards"] == []  # its card goes with it


def test_the_end_is_told_once(c: TestClient, models: Models, queue: FakeQueue, db: Session) -> None:
    talk, _ = given_and_read(c, models, queue, save=True)
    [item] = db.scalars(select(QuoteImport))
    count = len(c.get(f"/assistant/conversations/{talk}").json()["entries"])
    resume(db, item.id, None)  # type: ignore[arg-type]  # the job played twice
    assert len(c.get(f"/assistant/conversations/{talk}").json()["entries"]) == count
    assert len(quotes_of(db)) == 1


# ---------- who, and which file ------------------------------------------------------------


def test_two_files_two_quotes(c: TestClient, models: Models, queue: FakeQueue, db: Session) -> None:
    one, two = give(c), give(c, ("autre.xlsx", excel()))
    models.steps = [{"tools": [order(file=f"r-{i[:8]}", save=True) for i in (one, two)]}]
    models.steps.append({"answer": "Je lis les deux."})
    talk = say(c, "enregistre ces devis", None, one, two)["conversation_id"]
    queue.drain_quote_imports()
    assert len(quotes_of(db)) == 1  # the second has the same number: asked
    assert "déjà un devis EG-2025-041" in told(c, talk)["text"]


def test_without_a_file_it_says_how(c: TestClient, models: Models) -> None:
    models.steps = [order(save=True), {"answer": NO_FILE}]
    assert say(c, "enregistre mon ancien devis")["text"] == NO_FILE


def test_a_retry_keeps_the_file(
    c: TestClient, models: Models, queue: FakeQueue, db: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    file = give(c)
    working = llm._call_provider

    def broken(*_: Any, **__: Any) -> Any:
        raise llm.LlmProviderError("down")

    monkeypatch.setattr(llm, "_call_provider", broken)
    talk = c.post("/assistant/conversations", json={"channel": "text"}).json()["id"]
    body = {"text": "Lis ce devis.", "conversation_id": talk, "files": [file]}
    assert c.post("/assistant/messages", json=body).status_code == 503
    monkeypatch.setattr(llm, "_call_provider", working)
    models.steps = [order()]
    assert "Je lis" in say(c, "Lis ce devis.", talk)["text"]  # « Réessayer » : no file again
    asked = select(AssistantEntry).where(AssistantEntry.kind == "user")
    assert len(db.scalars(asked).all()) == 1


def test_an_account_without_prices_gives_no_quote(
    c: TestClient, models: Models, make_client: Factory, outbox: Outbox, db: Session
) -> None:
    colleague = colleague_of(c, make_client, outbox, sees_prices=False)
    body = {"text": "Lis ce devis.", "files": [give(c)]}
    assert colleague.post("/assistant/messages", json=body).status_code == 403


def test_the_file_of_another_company_is_not_found(
    c: TestClient, models: Models, make_client: Factory, outbox: Outbox, db: Session
) -> None:
    file = give(c)
    other = crm_company(make_client, outbox, db, n=2, modules=ALL)
    body = {"text": "Lis ce devis.", "files": [file]}
    assert other.post("/assistant/messages", json=body).status_code == 404


def test_the_quote_of_a_client_is_not_an_order_to_import(
    c: TestClient, models: Models, db: Session
) -> None:
    """A question about another quote leaves the file alone once it has been read."""
    quote = new_quote(c, new_client(c, "Dupont SA"), lump(93_600), title="Vitres")
    models.steps = [{"tool": "find", "args": {"what": "Dupont", "kind": "quote"}, "last": True}]
    assert say(c, "ouvre le devis Dupont")["open"] == f"/crm/devis/{quote['id']}"
