"""The profile and the CRM (US-1.8, ADR-099): one source, nothing taken without a click."""

from typing import Any

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from tests.api.crm_helpers import ALL, Factory, crm_company, new_agent, new_client
from tests.api.test_modules import set_modules
from tests.api.test_price_right import colleague_of
from tests.conftest import Outbox

MACHINE = {
    "kind": "equipment", "name": "Autolaveuse", "unit": "u", "stock_qty": "2",
    "brand": "Kärcher", "model": "B 40", "noise_db": 66, "ownership": "owned",
}  # fmt: skip
CONTRACT = {
    "title": "Entretien des bureaux", "annual_price_cents": 2_400_000, "starts_on": "2025-01-01",
}  # fmt: skip


def article(c: TestClient, **fields: Any) -> dict[str, Any]:
    res = c.post("/crm/products", json={"unit": "u", **fields})
    assert res.status_code == 201, res.text
    return dict(res.json())


def change(c: TestClient, item: dict[str, Any], **fields: Any) -> None:
    res = c.put(f"/crm/products/{item['id']}", json={**item, **fields})
    assert res.status_code == 200, res.text


def proposed(c: TestClient) -> dict[str, dict[str, Any]]:
    res = c.get("/profile/crm-proposals")
    assert res.status_code == 200, res.text
    return {p["title"]: p for p in res.json()["items"]}


def take(c: TestClient, *sources: str) -> dict[str, Any]:
    res = c.post("/profile/crm-proposals/accept", json={"sources": list(sources)})
    assert res.status_code == 200, res.text
    return dict(res.json())


def rows(c: TestClient, path: str) -> list[dict[str, Any]]:
    return list(c.get(f"/profile/{path}").json())


def test_a_machine_of_the_stock_enters_the_profile_on_a_click_and_follows_it(
    make_client: Factory, outbox: Outbox, db: Session
) -> None:
    c = crm_company(make_client, outbox, db)
    machine = article(c, **MACHINE)
    found = proposed(c)["Autolaveuse"]
    assert found["kind"] == "equipment" and found["detail"] == "Kärcher B 40, 2 en stock"
    assert rows(c, "equipment") == []  # nothing enters without a click
    take(c, found["source"])
    [line] = rows(c, "equipment")
    assert (line["origin"], line["brand"], line["quantity"], line["noise_db"]) == (
        "stock", "Kärcher", 2, 66,
    )  # fmt: skip
    assert "Autolaveuse" not in proposed(c)

    change(c, machine, noise_db=60, last_check_on="2026-11-02")
    c.post(f"/crm/products/{machine['id']}/count", json={"quantity": "3"})
    [line] = rows(c, "equipment")
    assert (line["noise_db"], line["last_check_on"], line["quantity"]) == (60, "2026-11-02", 3)

    refused = c.put(f"/profile/equipment/{line['id']}", json={**line, "noise_db": 50})
    assert refused.status_code == 409 and refused.json()["error"]["code"] == "from_crm"
    assert "Stock" in refused.json()["error"]["message"]
    assert c.put(f"/profile/equipment/{line['id']}", json=line).status_code == 200  # the same

    c.delete(f"/crm/products/{machine['id']}")  # archived: the company no longer has it
    assert rows(c, "equipment") == []


def test_an_article_that_becomes_a_product_changes_its_list(
    make_client: Factory, outbox: Outbox, db: Session
) -> None:
    c = crm_company(make_client, outbox, db)
    item = article(c, name="Détergent neutre", kind="equipment")
    take(c, proposed(c)["Détergent neutre"]["source"])
    change(c, item, kind="product", standard="Ecolabel européen", usage="Sols")
    assert rows(c, "equipment") == []
    [line] = rows(c, "products")
    assert (line["origin"], line["standard"], line["usage"]) == (
        "stock", "Ecolabel européen", "Sols",
    )  # fmt: skip


def test_a_line_of_the_same_name_is_linked_and_completes_the_article(
    make_client: Factory, outbox: Outbox, db: Session
) -> None:
    c = crm_company(make_client, outbox, db)
    c.post("/profile/equipment", json={"name": "autolaveuse", "quantity": 1, "noise_db": 70,
                                       "last_check_on": "2026-03-01"})  # fmt: skip
    machine = article(c, name="Autolaveuse", kind="equipment", brand="Kärcher", stock_qty="2")
    found = proposed(c)["Autolaveuse"]
    assert found["existing"] == "autolaveuse"
    take(c, found["source"])
    [line] = rows(c, "equipment")
    assert (line["name"], line["brand"], line["noise_db"], line["quantity"]) == (
        "Autolaveuse", "Kärcher", 70, 2,
    )  # fmt: skip
    [kept] = [p for p in c.get("/crm/products").json() if p["id"] == machine["id"]]
    assert kept["noise_db"] == 70 and kept["last_check_on"] == "2026-03-01"


def test_what_is_refused_is_not_proposed_again_until_asked(
    make_client: Factory, outbox: Outbox, db: Session
) -> None:
    c = crm_company(make_client, outbox, db)
    article(c, name="Aspirateur", kind="equipment")
    article(c, name="Monobrosse", kind="equipment")
    source = proposed(c)["Aspirateur"]["source"]
    res = c.post("/profile/crm-proposals/dismiss", json={"sources": [source]})
    assert res.json()["dismissed"] == 1 and set(proposed(c)) == {"Monobrosse"}
    take(c, proposed(c)["Monobrosse"]["source"])
    [line] = rows(c, "equipment")
    c.delete(f"/profile/equipment/{line['id']}")  # taken out of the profile: a refusal too
    assert proposed(c) == {}
    again = c.post("/profile/crm-proposals/again")
    assert {p["title"] for p in again.json()["items"]} == {"Aspirateur", "Monobrosse"}


def test_the_team_is_counted_by_qualification(
    make_client: Factory, outbox: Outbox, db: Session
) -> None:
    c = crm_company(make_client, outbox, db)
    first = new_agent(c, "Ana", qualification="Agent de propreté", contract_type="cdi")
    new_agent(c, "Bilal", qualification="agents de propreté", contract_type="cdi")
    new_agent(c, "Chloé", qualification="Agent de propreté", contract_type="cdd")
    new_agent(c, "Driss", qualification="Laveur de vitres")
    new_agent(c, "Emma")
    page = c.get("/profile/crm-proposals").json()
    assert page["agents_without_qualification"] == 1
    found = {p["title"]: p for p in page["items"]}
    assert found["Agent de propreté"]["detail"] == "3 personnes, 2 CDI, 1 CDD"
    take(c, *(p["source"] for p in found.values()))
    staff = {r["qualification"]: r for r in rows(c, "human-resources")}
    assert staff["Agent de propreté"]["count"] == 3
    assert staff["Agent de propreté"]["status"] == "2 CDI, 1 CDD"
    assert staff["Laveur de vitres"]["status"] is None
    c.delete(f"/crm/agents/{first}")
    line = {r["qualification"]: r for r in rows(c, "human-resources")}["Agent de propreté"]
    assert (line["count"], line["status"]) == (2, "1 CDI, 1 CDD")
    # what the team does not hold is still written in the profile
    path = f"/profile/human-resources/{line['id']}"
    assert c.put(path, json={**line, "description": "Formés au bionettoyage"}).status_code == 200
    assert c.put(path, json={**line, "count": 9}).json()["error"]["code"] == "from_crm"


def test_a_contract_and_a_finished_work_become_references(
    make_client: Factory, outbox: Outbox, db: Session
) -> None:
    c = crm_company(make_client, outbox, db)
    client = new_client(c, "Mairie de Pau", kind="public", postal_code="64000", city="Pau")
    contract = c.post("/crm/contracts", json={"client_id": client, **CONTRACT}).json()
    work = c.post("/crm/projects", json={"client_id": client, "title": "Remise en état"}).json()
    assert "Remise en état" not in proposed(c)  # not done yet
    c.post(f"/crm/projects/{work['id']}/finish")
    found = proposed(c)
    assert found["Entretien des bureaux"]["amount_cents"] == 2_400_000
    take(c, found["Entretien des bureaux"]["source"], found["Remise en état"]["source"])
    refs = {r["title"]: r for r in rows(c, "references")}
    ref = refs["Entretien des bureaux"]
    assert (ref["origin"], ref["client_name"], ref["client_type"]) == (
        "contract", "Mairie de Pau", "public",
    )  # fmt: skip
    assert (ref["amount_cents"], ref["location"], ref["department"]) == (2_400_000, "Pau", "64")
    assert "2025" in ref["description"] and refs["Remise en état"]["origin"] == "project"

    # completed in the profile; what the company did not change follows the contract
    path = f"/profile/references/{ref['id']}"
    assert c.put(path, json={**ref, "surface_m2": 1200, "title": "Bureaux"}).status_code == 200
    body = {**contract, "title": "Entretien général", "annual_price_cents": 3_000_000}
    body.pop("number")
    assert c.put(f"/crm/contracts/{contract['id']}", json=body).status_code == 200
    shown = c.get(f"/crm/clients/{client}").json()
    assert (
        c.put(f"/crm/clients/{client}", json={**shown, "name": "Ville de Pau"}).status_code == 200
    )
    ref = next(r for r in rows(c, "references") if r["origin"] == "contract")
    assert (ref["title"], ref["amount_cents"], ref["surface_m2"], ref["client_name"]) == (
        "Bureaux", 3_000_000, 1200, "Ville de Pau",
    )  # fmt: skip


def test_the_stock_takes_the_machines_and_products_of_the_profile(
    make_client: Factory, outbox: Outbox, db: Session
) -> None:
    """The CRM opened after the profile: nothing is typed twice."""
    c = crm_company(make_client, outbox, db, modules=("veille", "reponse"))
    c.post("/profile/equipment", json={"name": "Autolaveuse", "quantity": 2, "brand": "Nilfisk"})
    c.post("/profile/products", json={"name": "Détergent", "standard": "Ecolabel européen"})
    assert c.get("/profile/crm-proposals").status_code == 403
    set_modules(db, "user1@example.fr", list(ALL))
    lines = c.get("/crm/stock/profile-lines").json()
    assert {(ln["kind"], ln["name"]) for ln in lines} == {
        ("equipment", "Autolaveuse"), ("product", "Détergent"),
    }  # fmt: skip
    res = c.post("/crm/stock/profile-lines", json={"ids": [ln["id"] for ln in lines]})
    assert res.status_code == 200 and res.json() == []
    stock = {p["name"]: p for p in c.get("/crm/products").json()}
    assert (stock["Autolaveuse"]["brand"], stock["Autolaveuse"]["stock_qty"]) == ("Nilfisk", "2.00")
    assert stock["Détergent"]["standard"] == "Ecolabel européen"
    assert [r["origin"] for r in rows(c, "equipment") + rows(c, "products")] == ["stock", "stock"]
    assert proposed(c) == {}


def test_without_the_crm_a_line_is_the_profile_s_again(
    make_client: Factory, outbox: Outbox, db: Session
) -> None:
    c = crm_company(make_client, outbox, db)
    article(c, **MACHINE)
    take(c, proposed(c)["Autolaveuse"]["source"])
    set_modules(db, "user1@example.fr", ["veille", "reponse"])
    [line] = rows(c, "equipment")
    res = c.put(f"/profile/equipment/{line['id']}", json={**line, "noise_db": 50})
    assert res.status_code == 200 and (res.json()["noise_db"], res.json()["origin"]) == (50, None)


def test_proposals_of_another_company_are_never_taken(
    make_client: Factory, outbox: Outbox, db: Session
) -> None:
    a = crm_company(make_client, outbox, db, 1)
    b = crm_company(make_client, outbox, db, 2)
    article(a, **MACHINE)
    a.post("/profile/equipment", json={"name": "Balayeuse"})
    [line] = rows(a, "equipment")
    source = proposed(a)["Autolaveuse"]["source"]
    assert proposed(b) == {}
    res = b.post("/profile/crm-proposals/accept", json={"sources": [source]})
    assert res.status_code == 404 and rows(b, "equipment") == []
    res = b.post("/crm/stock/profile-lines", json={"ids": [line["id"]]})
    assert res.status_code == 404


def test_the_amount_of_a_contract_is_hidden_without_the_prices(
    make_client: Factory, outbox: Outbox, db: Session
) -> None:
    c = crm_company(make_client, outbox, db)
    c.post("/crm/contracts", json={"client_id": new_client(c, "Pharma"), **CONTRACT})
    office = colleague_of(c, make_client, outbox, sees_prices=False)
    found = proposed(office)["Entretien des bureaux"]
    assert found["amount_cents"] is None and "24 000" not in str(found)
    take(office, found["source"])
    assert rows(office, "references")[0]["amount_cents"] is None
    assert rows(c, "references")[0]["amount_cents"] == 2_400_000
