"""The assistant in the step « À remplir » (ADR-100): it says what is missing with the words of
the table, writes the answers, keeps them only when told, accepts a promise after a « oui »."""

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from tests.api.assistant_helpers import says
from tests.api.crm_helpers import crm_company
from tests.api.test_assistant_tools import ALL, talk, use
from tests.api.test_memoir import Factory, analyzed_bid
from tests.api.test_memoir_drafting import WriterModel, model  # noqa: F401
from tests.api.test_to_fill import asks, draft, rows, writer  # noqa: F401
from tests.conftest import FakeQueue, Outbox

DEPUTY = "Paul Girard, chef d'équipe, 6 ans d'expérience"


@pytest.fixture
def c(
    make_client: Factory, outbox: Outbox, db: Session, writer: WriterModel  # noqa: F811
) -> TestClient:
    return crm_company(make_client, outbox, db, modules=ALL)


@pytest.fixture
def bid(c: TestClient, queue: FakeQueue) -> str:
    return analyzed_bid(c, queue)


def named(c: TestClient) -> str:
    return str(c.get("/bids").json()[0]["title"])


def fill(c: TestClient, conversation: str | None = None, **answer: object) -> dict[str, object]:
    out = use(c, "fill_missing", conversation, what=named(c), answers=[answer])
    return dict(out)


def test_it_says_what_the_table_asks(c: TestClient, bid: str, db: Session) -> None:
    asks(db, bid, "Une astreinte est joignable le week-end")
    out = use(c, "read_tender", what=named(c), part="missing")
    assert out["open"] == f"/dossiers/{bid}?onglet=remplir"
    asked = {a["manque"]: a for a in out["facts"]["a_completer"]}
    deputy, on_call = asked["Suppléant du responsable"], asked["Astreinte et demandes urgentes"]
    assert deputy["exemple"].startswith("Paul Girard") and "absence" in deputy["explication"]
    assert on_call["demande_dans_le_dce"].endswith("CCTP.pdf, page 1)")
    assert out["facts"]["nombre"] >= len(asked)


def test_an_answer_is_written_and_kept_only_when_told(c: TestClient, bid: str) -> None:
    out = fill(c, missing="suppléant", answer=DEPUTY)
    assert out["ok"] and DEPUTY in out["facts"]["fait"], out
    assert "prochains dossiers" in out["facts"]["a_demander"]
    assert rows(c, bid)["deputy"]["value"] == DEPUTY and c.get("/profile/people").json() == []
    kept = fill(c, missing="suppléant", keep=True)
    assert kept["ok"] and "accord" in kept["facts"]["a_savoir"], kept
    [person] = c.get("/profile/people").json()
    assert (person["name"], person["agreed"]) == ("Paul Girard", False)
    # both said at once, for this tender only
    out = fill(c, missing="délai de remplacement", answer="4 heures", keep=False)
    assert out["ok"] and "a_demander" not in out["facts"], out
    assert rows(c, bid)["commitment:replacement"]["kept"] is False
    # worth for this tender: nothing to keep, nothing asked
    out = fill(c, missing="agents sur ce marché", answer="6 agents le matin")
    assert out["ok"] and "a_demander" not in out["facts"], out


def test_a_figure_nobody_said_is_asked(c: TestClient, bid: str, db: Session) -> None:
    conversation = talk(c)
    says(db, conversation, "réponds pour les agents")
    out = fill(c, conversation, missing="agents sur ce marché", answer="8 agents")
    assert not out["ok"] and "chiffre" in out["facts"]["a_demander"]
    assert rows(c, bid)["agents"]["state"] == "todo"


def test_a_line_of_a_list_is_added_in_the_profile(c: TestClient, bid: str) -> None:
    out = fill(c, missing="machines et matériel", answer="deux autolaveuses")
    assert not out["ok"] and "profile_line" in out["facts"]["a_demander"], out


def test_a_promise_is_accepted_after_a_yes(
    c: TestClient, bid: str, queue: FakeQueue, writer: WriterModel, db: Session  # noqa: F811
) -> None:
    writer.sentence = "\n\nUn agent absent est remplacé sous 4 heures."
    draft(c, queue, bid)
    out = use(c, "read_tender", what=named(c), part="missing")
    promised = [p["engagement"] for p in out["facts"]["a_confirmer"]]
    assert "Un agent absent est remplacé sous 4 heures." in promised
    conversation = talk(c)
    answer = {"missing": "Un agent absent est remplacé sous 4 heures.", "accept": True}
    asked = fill(c, conversation, **answer)
    assert not asked["ok"] and "sous 4 heures" in asked["facts"]["a_demander"], asked
    says(db, conversation)
    done = fill(c, conversation, **answer)
    assert done["ok"], done
    row = next(r for k, r in rows(c, bid).items() if k.startswith("promise:replacement"))
    assert row["state"] == "ok"
    changed = fill(c, missing="intervenir sous 2 heures", answer="Nous intervenons sous 3 heures.")
    assert changed["ok"], changed
    assert "sous 3 heures" in str(rows(c, bid))
