"""The CRM module in Pilao (module CRM, lot 1, spec §3)."""

from sqlalchemy.orm import Session

from tests.api.crm_helpers import Factory, crm_company
from tests.api.helpers import signed_in_client
from tests.api.test_modules import set_modules
from tests.conftest import Outbox


def test_a_new_company_has_no_crm(make_client: Factory, outbox: Outbox) -> None:
    c = signed_in_client(make_client, outbox)
    assert c.get("/auth/me").json()["modules"] == ["veille", "reponse"]


def test_rates_and_price_list_open_to_a_crm_only_company(
    make_client: Factory, outbox: Outbox, db: Session
) -> None:
    c = crm_company(make_client, outbox, db, modules=("crm",))
    assert c.get("/profile/rates").status_code == 200
    assert c.get("/profile/services").status_code == 200
    set_modules(db, "user1@example.fr", ["veille"])
    res = c.get("/profile/rates")
    assert res.status_code == 403 and res.json()["error"]["code"] == "module_disabled"


def test_labour_cost_and_service_cost_are_kept(
    make_client: Factory, outbox: Outbox, db: Session
) -> None:
    c = crm_company(make_client, outbox, db)
    res = c.put("/profile/rates", json={"hourly_rate_cents": 3000, "labour_cost_cents": 2200})
    assert res.status_code == 200, res.text
    assert c.get("/profile/rates").json()["labour_cost_cents"] == 2200
    # a screen that does not send it (the consultations' rates) leaves it as it is
    c.put("/profile/rates", json={"hourly_rate_cents": 3100})
    assert c.get("/profile/rates").json()["labour_cost_cents"] == 2200
    services = [{"name": "Vitrerie", "unit": "m²", "price_cents": 250, "cost_cents": 140}]
    assert c.put("/profile/services", json={"services": services}).status_code == 200
    assert c.get("/profile/services").json()[0]["cost_cents"] == 140
