"""The hours for the payroll (lot 3, ADR-060): each person's month, night, Sunday and holiday
minutes as « dont », the clocks to correct, in Excel for the accountant. No pay amount."""

import io
from datetime import datetime

from openpyxl import load_workbook
from sqlalchemy.orm import Session

from app.services.documents import PARIS
from tests.api.crm_helpers import Factory, clocked, crm_company, new_agent
from tests.conftest import Outbox


def paris(*a: int) -> datetime:
    return datetime(*a, tzinfo=PARIS)  # type: ignore[misc]


def test_the_month_of_each_agent(make_client: Factory, outbox: Outbox, db: Session) -> None:
    c = crm_company(make_client, outbox, db)
    karim = new_agent(c, "Karim Benali", hourly_cost_cents=2_000)
    clocked(c, db, karim, paris(2027, 1, 16, 20), paris(2027, 1, 16, 23))  # Saturday evening
    clocked(c, db, karim, paris(2027, 1, 17, 8), None)  # no departure
    clocked(c, db, karim, paris(2027, 2, 1, 8), paris(2027, 2, 1, 9))  # another month
    res = c.get("/crm/payroll", params={"month": "2027-01"})
    assert res.status_code == 200, res.text
    out = res.json()
    assert out["month"] == "2027-01"
    [a] = out["agents"]
    assert a["name"] == "Karim Benali"
    assert (a["minutes"], a["night_minutes"], a["sunday_minutes"], a["days"]) == (180, 120, 0, 1)
    assert a["holiday_minutes"] == 0
    assert a["cost_cents"] == 6_000 and a["to_fix"] == 1
    assert [line["to_fix"] for line in a["lines"]] == [False, True]
    assert a["lines"][0]["client_name"] == "Résidence du Parc"
    assert a["lines"][0]["minutes"] == 180 and a["lines"][1]["minutes"] == 0
    res = c.get("/crm/payroll.xlsx", params={"month": "2027-01"})
    assert "heures-2027-01.xlsx" in res.headers["content-disposition"]
    book = load_workbook(io.BytesIO(res.content))
    assert book.sheetnames == ["Totaux", "Détail"]
    assert list(book["Totaux"].iter_rows(values_only=True))[1][:6] == (
        "Karim Benali",
        3.0,
        2.0,
        0.0,
        0.0,
        1,
    )
    assert book["Détail"].max_row == 3


def test_no_cost_without_a_rate(make_client: Factory, outbox: Outbox, db: Session) -> None:
    c = crm_company(make_client, outbox, db)
    nadia = new_agent(c, "Nadia Roux")
    clocked(c, db, nadia, paris(2027, 1, 11, 8), paris(2027, 1, 11, 10))
    [a] = c.get("/crm/payroll", params={"month": "2027-01"}).json()["agents"]
    assert a["cost_cents"] is None
    c.put("/profile/rates", json={"labour_cost_cents": 2_200})
    [a] = c.get("/crm/payroll", params={"month": "2027-01"}).json()["agents"]
    assert a["cost_cents"] == 4_400


def test_a_badly_written_month_is_refused(
    make_client: Factory, outbox: Outbox, db: Session
) -> None:
    c = crm_company(make_client, outbox, db)
    assert c.get("/crm/payroll", params={"month": "2027-13"}).status_code == 422
    assert c.get("/crm/payroll", params={"month": "janvier"}).status_code == 422


def test_payroll_stays_in_its_company(make_client: Factory, outbox: Outbox, db: Session) -> None:
    c = crm_company(make_client, outbox, db)
    karim = new_agent(c, "Karim Benali")
    clocked(c, db, karim, paris(2027, 1, 11, 8), paris(2027, 1, 11, 10))
    c2 = crm_company(make_client, outbox, db, n=2)
    assert c2.get("/crm/payroll", params={"month": "2027-01"}).json()["agents"] == []
    other = crm_company(make_client, outbox, db, modules=("veille",), n=3)
    assert other.get("/crm/payroll", params={"month": "2027-01"}).status_code == 403
