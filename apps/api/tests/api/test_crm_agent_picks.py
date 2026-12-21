"""CRM lot 4 (ADR-061): the agent's phone — the lists « à emporter » of today and tomorrow,
« Il manque… » reported on site. Never a price, a supplier or an order."""

import re
from datetime import timedelta

from sqlalchemy import text
from sqlalchemy.orm import Session

from tests.api.crm_helpers import (
    Factory,
    agent_link,
    contract_for,
    crm_company,
    new_agent,
    new_product,
    paris_today,
    product,
    public_client,
    visit_on,
)
from tests.conftest import Outbox


def test_the_agent_sees_and_loads_today_and_tomorrow_without_any_price(
    make_client: Factory, outbox: Outbox, db: Session
) -> None:
    c = crm_company(make_client, outbox, db)
    karim = new_agent(c, "Karim")
    token = agent_link(c, karim)
    contract = contract_for(c)
    bags = new_product(c, stock_qty="10", cost_cents=450, price_cents=900, supplier_ref="SAC90")
    c.put(
        f"/crm/contracts/{contract}/picks",
        json={"items": [{"product_id": bags, "quantity": "2"}]},
    )
    tomorrow = paris_today() + timedelta(days=1)
    visit_on(c, f"/crm/contracts/{contract}/visits", tomorrow, [karim])
    phone = public_client(make_client)
    page = phone.get(f"/agent/{token}")
    assert page.status_code == 200, page.text
    picks = page.json()["picks"]
    assert [(d["day"], len(d["lines"])) for d in picks] == [
        (str(paris_today()), 0),
        (str(tomorrow), 1),
    ]
    line = picks[1]["lines"][0]
    assert (line["name"], line["quantity"], line["clients"], line["loaded"]) == (
        "Sac poubelle 90 l",
        "2.00",
        ["Résidence Les Pins"],
        False,
    )
    assert not re.search(r"cost|price|supplier|cents|SAC90|order", page.text)
    res = phone.post(
        f"/agent/{token}/picks",
        json={"day": str(tomorrow), "product_id": bags, "loaded": True},
    )
    assert res.status_code == 200, res.text
    assert res.json()[1]["lines"][0]["loaded"] is True
    assert product(c, bags)["stock_qty"] == "8.00"
    loaded = c.get(f"/crm/picks?day={tomorrow}").json()["lists"][0]["lines"][0]
    assert loaded["loaded"] is True
    moves = c.get(f"/crm/products/{bags}/moves").json()["items"]
    assert moves[0]["who"] == "Karim"
    phone.post(
        f"/agent/{token}/picks",
        json={"day": str(tomorrow), "product_id": bags, "loaded": False},
    )
    assert product(c, bags)["stock_qty"] == "10.00"


def test_a_missing_reported_on_site_goes_to_the_next_visit(
    make_client: Factory, outbox: Outbox, db: Session
) -> None:
    c = crm_company(make_client, outbox, db)
    karim = new_agent(c, "Karim")
    token = agent_link(c, karim)
    contract = contract_for(c)
    soap = new_product(c, "Savon 5 l", unit="bidon", stock_qty="10")
    url = f"/crm/contracts/{contract}/visits"
    now = visit_on(c, url, paris_today(), [karim])
    later = visit_on(c, url, paris_today() + timedelta(days=3), [karim])
    phone = public_client(make_client)
    body = {"product_id": soap, "quantity": "4", "note": "Réserve vide"}
    res = phone.post(f"/agent/{token}/visits/{now}/missing", json=body)
    assert res.status_code == 409 and res.json()["error"]["code"] == "not_arrived"
    phone.post(f"/agent/{token}/visits/{now}/arrive")
    res = phone.post(f"/agent/{token}/visits/{now}/missing", json=body)
    assert res.status_code == 200, res.text
    visit = res.json()
    assert visit["can_report"] is True
    (reported,) = visit["missing"]
    assert (reported["product_name"], reported["quantity"], reported["note"]) == (
        "Savon 5 l",
        "4.00",
        "Réserve vide",
    )
    assert reported["loaded"] is False
    # never on the visit it was reported from (the agent is still there): on the next one
    assert c.get(f"/crm/visits/{now}/picks").json() == []
    lines = c.get(f"/crm/visits/{later}/picks").json()
    assert [(ln["product_name"], ln["sources"]) for ln in lines] == [("Savon 5 l", ["missing"])]
    phone.post(f"/agent/{token}/visits/{now}/leave")
    lines = c.get(f"/crm/visits/{later}/picks").json()
    assert [(ln["product_name"], ln["quantity"]) for ln in lines] == [("Savon 5 l", "4.00")]
    res = phone.delete(f"/agent/{token}/visits/{now}/missing/{reported['id']}")
    assert res.status_code == 200 and res.json()["missing"] == []
    assert c.get(f"/crm/visits/{later}/picks").json() == []
    # once loaded, it is not taken back
    res = phone.post(f"/agent/{token}/visits/{now}/missing", json=body)
    extra = res.json()["missing"][0]["id"]
    db.execute(
        text("update crm_visits set day = :d where id = :id"),
        {"d": paris_today(), "id": later},
    )
    db.commit()
    c.post(f"/crm/visits/{later}/picks/{soap}/load")
    res = phone.delete(f"/agent/{token}/visits/{now}/missing/{extra}")
    assert res.status_code == 409 and res.json()["error"]["code"] == "loaded"
    assert phone.get(f"/agent/{token}").json()["days"][0]["visits"][0]["missing"][0]["loaded"]


def test_the_agent_cannot_load_the_day_after_tomorrow(
    make_client: Factory, outbox: Outbox, db: Session
) -> None:
    c = crm_company(make_client, outbox, db)
    karim = new_agent(c, "Karim")
    token = agent_link(c, karim)
    bags = new_product(c)
    later = paris_today() + timedelta(days=2)
    res = public_client(make_client).post(
        f"/agent/{token}/picks", json={"day": str(later), "product_id": bags, "loaded": True}
    )
    assert res.status_code == 409 and res.json()["error"]["code"] == "not_today"


def test_an_agent_cannot_report_on_someone_elses_visit(
    make_client: Factory, outbox: Outbox, db: Session
) -> None:
    c = crm_company(make_client, outbox, db)
    karim, lina = new_agent(c, "Karim"), new_agent(c, "Lina")
    token = agent_link(c, karim)
    visit = visit_on(c, f"/crm/contracts/{contract_for(c)}/visits", paris_today(), [lina])
    soap = new_product(c)
    phone = public_client(make_client)
    res = phone.post(f"/agent/{token}/visits/{visit}/missing", json={"product_id": soap})
    assert res.status_code == 404
    # nor report another company's article
    c2 = crm_company(make_client, outbox, db, n=2)
    theirs = new_product(c2)
    mine = visit_on(c, f"/crm/contracts/{contract_for(c, 'Mairie')}/visits", paris_today(), [karim])
    phone.post(f"/agent/{token}/visits/{mine}/arrive")
    res = phone.post(f"/agent/{token}/visits/{mine}/missing", json={"product_id": theirs})
    assert res.status_code == 422 and res.json()["error"]["code"] == "unknown_product"


def test_a_machine_is_never_noted_as_used_on_a_visit(
    make_client: Factory, outbox: Outbox, db: Session
) -> None:
    """Equipment comes back: noted as used, its cost would land in the margin."""
    c = crm_company(make_client, outbox, db)
    karim = new_agent(c, "Karim")
    token = agent_link(c, karim)
    vacuum = new_product(c, "Aspirateur", unit="pièce", kind="equipment", cost_cents=30_000)
    new_product(c, "Savon 5 l", unit="bidon")
    visit = visit_on(c, f"/crm/contracts/{contract_for(c)}/visits", paris_today(), [karim])
    res = c.post(f"/crm/visits/{visit}/usages", json={"product_id": vacuum, "quantity": "1"})
    assert res.status_code == 422 and res.json()["error"]["code"] == "equipment"
    phone = public_client(make_client)
    phone.post(f"/agent/{token}/visits/{visit}/arrive")
    body = {"product_id": vacuum, "quantity": "1"}
    res = phone.post(f"/agent/{token}/visits/{visit}/usages", json=body)
    assert res.status_code == 422 and res.json()["error"]["code"] == "equipment"
    assert c.get(f"/crm/visits/{visit}").json()["usages"] == []
    kinds = {p["name"]: p["kind"] for p in phone.get(f"/agent/{token}").json()["products"]}
    assert kinds == {"Aspirateur": "equipment", "Savon 5 l": "product"}
    # « Il manque… » still takes a machine
    res = phone.post(f"/agent/{token}/visits/{visit}/missing", json={"product_id": vacuum})
    assert res.status_code == 200, res.text
