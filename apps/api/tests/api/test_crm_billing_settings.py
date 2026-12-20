"""The billing settings of the CRM (lot 3, ADR-060), and the new fields of the clients, the
products and the contracts."""

import pytest
from sqlalchemy.orm import Session

from tests.api.crm_helpers import BILLING, Factory, crm_company, new_client, paris_today
from tests.api.test_crm_contracts import contract_body
from tests.conftest import Outbox


def test_billing_settings_have_defaults(make_client: Factory, outbox: Outbox, db: Session) -> None:
    c = crm_company(make_client, outbox, db)
    s = c.get("/crm/billing-settings").json()
    assert s["payment_days"] == 30 and s["vat_regime"] == "normal"
    assert s["penalty_text"] == "trois fois le taux d'intérêt légal"
    assert s["last_number"] is None and s["next_number"] == f"F-{paris_today().year}-0001"


def test_billing_settings_are_saved_and_cleaned(
    make_client: Factory, outbox: Outbox, db: Session
) -> None:
    c = crm_company(make_client, outbox, db)
    res = c.put(
        "/crm/billing-settings",
        json={
            **BILLING,
            "iban": "fr76 3000 6000 0112 3456 7890 189",
            "vat_number": "fr 44 732829320",
            "invoice_prefix": "FA",
        },
    )
    assert res.status_code == 200
    body = res.json()
    assert body["iban"] == "FR76 3000 6000 0112 3456 7890 189"
    assert body["vat_number"] == "FR44732829320"
    assert body["next_number"] == f"FA-{paris_today().year}-0001"
    assert c.get("/crm/billing-settings").json()["registry"] == "RCS Lyon"


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("iban", "FR7630006000011234567890188"),
        ("vat_number", "FR12345"),
        ("invoice_prefix", "AV"),
        ("invoice_prefix", "F/X"),
        ("payment_days", 61),
        ("bic", "AGRI"),
    ],
)
def test_bad_billing_values_are_refused(
    make_client: Factory, outbox: Outbox, db: Session, field: str, value: object
) -> None:
    c = crm_company(make_client, outbox, db)
    assert c.put("/crm/billing-settings", json={**BILLING, field: value}).status_code == 422


def test_new_fields_of_clients_products_and_contracts(
    make_client: Factory, outbox: Outbox, db: Session
) -> None:
    c = crm_company(make_client, outbox, db)
    cl = new_client(c, "Résidence Les Tilleuls", vat_number="FR44732829320")
    assert c.get(f"/crm/clients/{cl}").json()["vat_number"] == "FR44732829320"
    assert c.post("/crm/clients", json={"name": "X", "vat_number": "FR1"}).status_code == 422
    p = c.post(
        "/crm/products",
        json={"name": "Détergent", "unit": "litre", "cost_cents": 400, "price_cents": 650},
    ).json()
    assert p["price_cents"] == 650
    k = c.post(
        "/crm/contracts",
        json={
            **contract_body(cl),
            "billing_timing": "start",
            "engagement_number": "EJ-42",
            "service_code": "SERV1",
            "vat_bp": 1000,
        },
    ).json()
    assert (k["billing_timing"], k["engagement_number"], k["vat_bp"]) == ("start", "EJ-42", 1000)
    assert c.post("/crm/contracts", json={**contract_body(cl), "vat_bp": 1900}).status_code == 422


def test_billing_settings_stay_in_their_company(
    make_client: Factory, outbox: Outbox, db: Session
) -> None:
    c = crm_company(make_client, outbox, db)
    c.put("/crm/billing-settings", json=BILLING)
    c2 = crm_company(make_client, outbox, db, n=2)
    assert c2.get("/crm/billing-settings").json()["vat_number"] is None


def test_billing_settings_need_the_crm(make_client: Factory, outbox: Outbox, db: Session) -> None:
    c = crm_company(make_client, outbox, db, modules=("veille",))
    assert c.get("/crm/billing-settings").json()["error"]["code"] == "module_disabled"
