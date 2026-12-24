"""« Le point du jour » (ADR-086): what the window opens on, with the rights of the person."""

import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import update
from sqlalchemy.orm import Session

from app.db.models import AssistantReminder, Organization, Quote, Tender, TenderMatch
from app.domain.assistant import long_day
from tests.api.crm_helpers import Factory, crm_company, new_client, paris_today, visit_on
from tests.api.test_assistant_tools import ALL, use
from tests.api.test_bids import new_bid
from tests.api.test_crm_contracts import new_contract
from tests.api.test_crm_dashboard import sent_quote
from tests.api.test_exports import FakeConverter
from tests.api.test_price_right import colleague_of
from tests.conftest import FakeQueue, Outbox


@pytest.fixture
def c(make_client: Factory, outbox: Outbox, db: Session) -> TestClient:
    return crm_company(make_client, outbox, db, modules=ALL)


def brief(c: TestClient) -> Any:
    res = c.get("/assistant/brief")
    assert res.status_code == 200, res.text
    return res.json()


def test_a_quiet_day(c: TestClient) -> None:
    out = brief(c)
    assert (out["day"], out["lines"], out["more"]) == (long_day(paris_today()), [], 0)


def test_the_most_pressing_first(c: TestClient, db: Session) -> None:
    client = new_client(c, "Dupont SA")
    contract = new_contract(c, client, title="Entretien")
    visit_on(c, f"/crm/contracts/{contract['id']}/visits", paris_today(), start="23:58")
    new_bid(c, deadline_at=(datetime.now(UTC) + timedelta(days=1)).isoformat())
    use(c, "remind", text="Appeler Dupont", in_minutes=5)
    db.execute(update(AssistantReminder).values(due_at=datetime.now(UTC) - timedelta(minutes=1)))
    db.commit()
    lines = brief(c)["lines"]
    assert [x["kind"] for x in lines][:3] == ["reminder", "urgent", "visits"]
    assert lines[0]["title"] == "Appeler Dupont" and lines[0]["id"]
    assert "Nettoyage des écoles" in lines[1]["title"]
    assert lines[2]["title"] == "1 passage aujourd'hui"
    assert lines[2]["detail"] == "Le premier à 23:58, chez Dupont SA"
    told = use(c, "to_do")["facts"]  # « fais-moi le point », aloud
    assert told["rappels"][0]["rappel"] == "Appeler Dupont"
    assert "1 passage aujourd'hui" in [x["quoi"] for x in told["aussi"]]


def test_a_reminder_of_another_day_waits(c: TestClient) -> None:
    day = (paris_today() + timedelta(days=2)).isoformat()
    use(c, "remind", text="Payer l'URSSAF", day=day)
    assert brief(c)["lines"] == []


def test_the_new_notices(c: TestClient, db: Session) -> None:
    org = db.query(Organization).one()
    now = datetime.now(UTC)
    for n, (score, seen, scored) in enumerate(
        [(90, None, now), (70, None, now), (30, None, now), (95, now, now)]
        + [(95, None, now - timedelta(days=8))]
    ):
        tender = Tender(source="boamp", source_id=f"t{n}", title=f"Annonce {n}", raw={})
        db.add(tender)
        db.flush()
        db.add(
            TenderMatch(
                org_id=org.id, tender_id=tender.id, score=score, viewed_at=seen, scored_at=scored
            )
        )
    db.commit()
    [line] = brief(c)["lines"]
    assert (line["title"], line["detail"]) == ("2 nouvelles annonces pour vous", "Annonce 0")


def test_what_an_account_may_not_see_is_not_told(
    c: TestClient, make_client: Factory, outbox: Outbox, db: Session, queue: FakeQueue
) -> None:
    quote = sent_quote(c, queue, FakeConverter(), new_client(c, "Dupont SA"))
    db.get_one(Quote, uuid.UUID(quote)).sent_at = datetime.now(UTC) - timedelta(days=30)
    db.commit()
    [line] = brief(c)["lines"]
    assert (line["kind"], line["href"]) == ("quote_follow_up", f"/crm/devis/{quote}")
    assert line["detail"].startswith("À relancer : envoyé le ")
    office = colleague_of(c, make_client, outbox, sees_prices=False)
    assert brief(office)["lines"] == []
    db.execute(update(Organization).values(modules=["crm"]))
    db.commit()
    assert c.get("/assistant/brief").status_code == 403
