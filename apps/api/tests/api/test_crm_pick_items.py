"""CRM lot 4 (ADR-061): the list « à emporter » of a contract or a work, with its rhythm."""

from sqlalchemy.orm import Session

from tests.api.crm_helpers import Factory, bare_project, contract_for, crm_company, new_product
from tests.conftest import Outbox


def test_a_contract_keeps_its_list_in_order(
    make_client: Factory, outbox: Outbox, db: Session
) -> None:
    c = crm_company(make_client, outbox, db)
    contract = contract_for(c)
    bags, soap = new_product(c), new_product(c, name="Savon 5 l", unit="bidon")
    body = {
        "items": [
            {"product_id": soap, "quantity": "1", "rhythm": "month"},
            {"product_id": bags, "quantity": "2"},
        ]
    }
    res = c.put(f"/crm/contracts/{contract}/picks", json=body)
    assert res.status_code == 200, res.text
    got = c.get(f"/crm/contracts/{contract}/picks").json()
    assert [(i["product_name"], i["unit"], i["quantity"], i["rhythm"]) for i in got] == [
        ("Savon 5 l", "bidon", "1.00", "month"),
        ("Sac poubelle 90 l", "rouleau", "2.00", "each"),
    ]
    # the whole list is replaced
    c.put(f"/crm/contracts/{contract}/picks", json={"items": [body["items"][1]]})
    assert [i["product_id"] for i in c.get(f"/crm/contracts/{contract}/picks").json()] == [bags]


def test_a_project_has_its_own_list(make_client: Factory, outbox: Outbox, db: Session) -> None:
    c = crm_company(make_client, outbox, db)
    project = bare_project(c)
    ladder = new_product(c, "Échelle", unit="pièce", kind="equipment")
    body = {"items": [{"product_id": ladder, "quantity": "1", "rhythm": "week"}]}
    assert c.put(f"/crm/projects/{project}/picks", json=body).status_code == 200
    got = c.get(f"/crm/projects/{project}/picks").json()
    assert [(i["product_name"], i["kind"], i["rhythm"]) for i in got] == [
        ("Échelle", "equipment", "week")
    ]
    assert c.get(f"/crm/contracts/{contract_for(c)}/picks").json() == []


def test_an_archived_product_is_refused(make_client: Factory, outbox: Outbox, db: Session) -> None:
    c = crm_company(make_client, outbox, db)
    contract = contract_for(c)
    gone = new_product(c)
    c.delete(f"/crm/products/{gone}")
    res = c.put(
        f"/crm/contracts/{contract}/picks",
        json={"items": [{"product_id": gone, "quantity": "1"}]},
    )
    assert res.status_code == 422 and res.json()["error"]["code"] == "unknown_product"
    bad = c.put(
        f"/crm/contracts/{contract}/picks",
        json={"items": [{"product_id": new_product(c), "quantity": "1", "rhythm": "daily"}]},
    )
    assert bad.status_code == 422


def test_fifty_lines_at_most(make_client: Factory, outbox: Outbox, db: Session) -> None:
    c = crm_company(make_client, outbox, db)
    contract = contract_for(c)
    pid = new_product(c)
    items = [{"product_id": pid, "quantity": "1"}] * 51
    assert c.put(f"/crm/contracts/{contract}/picks", json={"items": items}).status_code == 422
    res = c.put(f"/crm/contracts/{contract}/picks", json={"items": items[:50]})
    assert res.status_code == 200


def test_another_company_cannot_read_or_write_the_list(
    make_client: Factory, outbox: Outbox, db: Session
) -> None:
    c1 = crm_company(make_client, outbox, db)
    contract, project = contract_for(c1), bare_project(c1)
    c2 = crm_company(make_client, outbox, db, n=2)
    mine = new_product(c2)
    body = {"items": [{"product_id": mine, "quantity": "1"}]}
    for url in (f"/crm/contracts/{contract}/picks", f"/crm/projects/{project}/picks"):
        assert c2.get(url).status_code == 404
        assert c2.put(url, json=body).status_code == 404
    # nor use another company's article
    theirs = new_product(c1)
    res = c2.put(
        f"/crm/contracts/{contract_for(c2)}/picks",
        json={"items": [{"product_id": theirs, "quantity": "1"}]},
    )
    assert res.status_code == 422


def test_picks_need_the_crm(make_client: Factory, outbox: Outbox, db: Session) -> None:
    c = crm_company(make_client, outbox, db, modules=("reponse",))
    res = c.get(f"/crm/contracts/{'0' * 8}-0000-0000-0000-{'0' * 12}/picks")
    assert res.json()["error"]["code"] == "module_disabled"
