"""CRM lot 4 (ADR-061): the day's lists « à emporter », one per agent."""

from datetime import timedelta

from sqlalchemy.orm import Session

from tests.api.crm_helpers import (
    Factory,
    contract_for,
    crm_company,
    new_agent,
    new_product,
    paris_today,
    product,
    visit_on,
)
from tests.conftest import Outbox


def test_an_agents_day_adds_up_its_visits_and_loads_them_together(
    make_client: Factory, outbox: Outbox, db: Session
) -> None:
    c = crm_company(make_client, outbox, db)
    karim = new_agent(c, "Karim")
    a, b = contract_for(c, "Résidence Les Pins"), contract_for(c, "Mairie")
    bags = new_product(c, stock_qty="10")
    for k, start in ((a, "07:00"), (b, "10:00")):
        c.put(f"/crm/contracts/{k}/picks", json={"items": [{"product_id": bags, "quantity": "2"}]})
        visit_on(c, f"/crm/contracts/{k}/visits", paris_today(), [karim], start=start)
    res = c.get("/crm/picks", params={"day": str(paris_today())})
    assert res.status_code == 200, res.text
    day = res.json()
    (only,) = day["lists"]
    line = only["lines"][0]
    assert (only["agent_name"], line["quantity"], len(line["parts"])) == ("Karim", "4.00", 2)
    assert [p["client_name"] for p in line["parts"]] == ["Résidence Les Pins", "Mairie"]
    assert [v["client_name"] for v in only["visits"]] == ["Résidence Les Pins", "Mairie"]
    assert (only["loaded"], only["total"], line["loaded"]) == (0, 1, False)
    assert day["week"][0] == {"day": str(paris_today()), "to_load": 2}
    assert len(day["week"]) == 7
    body = {"day": str(paris_today()), "agent_id": karim, "product_id": bags, "loaded": True}
    res = c.post("/crm/picks/load", json=body)
    assert res.status_code == 200, res.text
    assert res.json()["lists"][0]["lines"][0]["loaded"] is True
    assert res.json()["week"][0]["to_load"] == 0
    assert product(c, bags)["stock_qty"] == "6.00"
    c.post("/crm/picks/load", json={**body, "loaded": False})
    assert product(c, bags)["stock_qty"] == "10.00"


def test_two_agents_on_one_visit_share_its_lines(
    make_client: Factory, outbox: Outbox, db: Session
) -> None:
    c = crm_company(make_client, outbox, db)
    karim, lina = new_agent(c, "Karim"), new_agent(c, "Lina")
    contract = contract_for(c)
    bags = new_product(c)
    c.put(
        f"/crm/contracts/{contract}/picks",
        json={"items": [{"product_id": bags, "quantity": "2"}]},
    )
    visit_on(c, f"/crm/contracts/{contract}/visits", paris_today(), [karim, lina])
    lists = c.get("/crm/picks", params={"day": str(paris_today())}).json()["lists"]
    assert [(lst["agent_name"], lst["lines"][0]["quantity"]) for lst in lists] == [
        ("Karim", "2.00"),
        ("Lina", "2.00"),
    ]
    body = {"day": str(paris_today()), "agent_id": karim, "product_id": bags, "loaded": True}
    lists = c.post("/crm/picks/load", json=body).json()["lists"]
    assert [lst["lines"][0]["loaded"] for lst in lists] == [True, True]
    mine = c.get("/crm/picks", params={"day": str(paris_today()), "agent_id": lina}).json()
    assert [lst["agent_name"] for lst in mine["lists"]] == ["Lina"]


def test_a_visit_without_agent_has_its_own_list(
    make_client: Factory, outbox: Outbox, db: Session
) -> None:
    c = crm_company(make_client, outbox, db)
    contract = contract_for(c)
    bags = new_product(c)
    c.put(
        f"/crm/contracts/{contract}/picks",
        json={"items": [{"product_id": bags, "quantity": "2"}]},
    )
    tomorrow = paris_today() + timedelta(days=1)
    visit_on(c, f"/crm/contracts/{contract}/visits", tomorrow)
    lists = c.get("/crm/picks", params={"day": str(tomorrow)}).json()["lists"]
    assert [(lst["agent_id"], lst["agent_name"]) for lst in lists] == [(None, "Sans agent")]
    body = {"day": str(tomorrow), "agent_id": None, "product_id": bags, "loaded": True}
    assert c.post("/crm/picks/load", json=body).json()["lists"][0]["loaded"] == 1


def test_a_list_without_lines_is_left_out(
    make_client: Factory, outbox: Outbox, db: Session
) -> None:
    c = crm_company(make_client, outbox, db)
    karim = new_agent(c, "Karim")
    visit_on(c, f"/crm/contracts/{contract_for(c)}/visits", paris_today(), [karim])
    assert c.get("/crm/picks", params={"day": str(paris_today())}).json()["lists"] == []


def test_a_past_day_cannot_be_loaded(make_client: Factory, outbox: Outbox, db: Session) -> None:
    c = crm_company(make_client, outbox, db)
    yesterday = paris_today() - timedelta(days=1)
    body = {"day": str(yesterday), "agent_id": None, "product_id": new_product(c), "loaded": True}
    res = c.post("/crm/picks/load", json=body)
    assert res.status_code == 409 and res.json()["error"]["code"] == "past"


def test_another_company_sees_no_day_list(
    make_client: Factory, outbox: Outbox, db: Session
) -> None:
    c1 = crm_company(make_client, outbox, db)
    contract = contract_for(c1)
    bags = new_product(c1, stock_qty="10")
    c1.put(
        f"/crm/contracts/{contract}/picks",
        json={"items": [{"product_id": bags, "quantity": "2"}]},
    )
    visit_on(c1, f"/crm/contracts/{contract}/visits", paris_today())
    c2 = crm_company(make_client, outbox, db, n=2)
    assert c2.get("/crm/picks", params={"day": str(paris_today())}).json()["lists"] == []
    body = {"day": str(paris_today()), "agent_id": None, "product_id": bags, "loaded": True}
    c2.post("/crm/picks/load", json=body)
    assert product(c1, bags)["stock_qty"] == "10.00"


def test_day_lists_need_the_crm(make_client: Factory, outbox: Outbox, db: Session) -> None:
    c = crm_company(make_client, outbox, db, modules=("reponse",))
    res = c.get("/crm/picks", params={"day": str(paris_today())})
    assert res.json()["error"]["code"] == "module_disabled"


def test_loading_keeps_the_page_on_the_agent_shown(
    make_client: Factory, outbox: Outbox, db: Session
) -> None:
    """The page filtered on one agent sends its filter: the answer stays on that agent."""
    c = crm_company(make_client, outbox, db)
    karim, lina = new_agent(c, "Karim"), new_agent(c, "Lina")
    bags = new_product(c)
    for name, agent in (("Résidence Les Pins", karim), ("Mairie", lina)):
        contract = contract_for(c, name)
        c.put(
            f"/crm/contracts/{contract}/picks",
            json={"items": [{"product_id": bags, "quantity": "2"}]},
        )
        visit_on(c, f"/crm/contracts/{contract}/visits", paris_today(), [agent])
    body = {"day": str(paris_today()), "agent_id": karim, "product_id": bags, "loaded": True}
    res = c.post("/crm/picks/load", params={"agent_id": karim}, json=body)
    assert res.status_code == 200, res.text
    assert [lst["agent_name"] for lst in res.json()["lists"]] == ["Karim"]
    assert res.json()["week"][0]["to_load"] == 0  # Karim's: Lina's line is not counted
    whole = c.post("/crm/picks/load", json=body).json()
    assert [lst["agent_name"] for lst in whole["lists"]] == ["Karim", "Lina"]
    assert whole["week"][0]["to_load"] == 1
