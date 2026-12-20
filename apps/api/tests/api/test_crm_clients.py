"""The clients of the CRM (module CRM, lot 1, spec §4 and §8)."""

import io
import uuid
from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient
from openpyxl import Workbook
from sqlalchemy.orm import Session

from app.db.models import Bid
from app.integrations.recherche_entreprises import (
    CompanyInfo,
    CompanyLookupUnavailable,
    get_company_directory,
)
from app.main import app
from app.services.crm_clients import ensure_bid_client
from tests.api.crm_helpers import (
    Factory,
    billing_ready,
    crm_company,
    invoice_client,
    issued,
    new_client,
    new_invoice,
)
from tests.api.helpers import signed_in_client, valid_siret
from tests.conftest import FakeQueue, Outbox

SIRET = valid_siret("5521234500001")


def test_crm_routes_need_the_module(make_client: Factory, outbox: Outbox) -> None:
    c = signed_in_client(make_client, outbox)
    res = c.get("/crm/clients")
    assert res.status_code == 403 and res.json()["error"]["code"] == "module_disabled"


def test_create_find_and_list_a_client(make_client: Factory, outbox: Outbox, db: Session) -> None:
    c = crm_company(make_client, outbox, db)
    res = c.post(
        "/crm/clients",
        json={
            "kind": "company",
            "name": "Résidence Les Tilleuls",
            "siret": SIRET[:3] + " " + SIRET[3:],  # typed with a space
            "city": "Lyon",
            "phone": "04 72 00 00 00",
        },
    )
    assert res.status_code == 201, res.text
    assert res.json()["siret"] == SIRET
    item = c.get("/crm/clients", params={"kind": "company", "q": "tilleul"}).json()[0]
    assert (
        item["name"],
        item["open_quotes"],
        item["active_contracts"],
        item["signed_ht_cents"],
    ) == (
        "Résidence Les Tilleuls",
        0,
        0,
        0,
    )
    assert c.get("/crm/clients", params={"q": SIRET}).json()[0]["name"] == "Résidence Les Tilleuls"
    assert c.get("/crm/clients", params={"kind": "individual"}).json() == []
    assert c.get("/crm/clients", params={"with_contract": "true"}).json() == []


def test_the_list_is_sorted_by_name(make_client: Factory, outbox: Outbox, db: Session) -> None:
    c = crm_company(make_client, outbox, db)
    for name in ("Zénith", "école Jules Ferry", "Boulangerie"):
        new_client(c, name)
    assert [i["name"] for i in c.get("/crm/clients").json()] == [
        "Boulangerie",
        "école Jules Ferry",
        "Zénith",
    ]


def test_the_same_siret_is_refused(make_client: Factory, outbox: Outbox, db: Session) -> None:
    c = crm_company(make_client, outbox, db)
    new_client(c, "Résidence Les Tilleuls", siret=SIRET)
    res = c.post("/crm/clients", json={"kind": "company", "name": "Autre", "siret": SIRET})
    assert res.status_code == 409
    assert res.json()["error"] == {
        "code": "duplicate",
        "message": "Ce client existe déjà : Résidence Les Tilleuls.",
    }


def test_bad_fields_are_refused(make_client: Factory, outbox: Outbox, db: Session) -> None:
    c = crm_company(make_client, outbox, db)
    bad = [
        {"kind": "company", "name": "X", "siret": "12345678900000"},  # wrong check digit
        {"kind": "company", "name": " "},
        {"kind": "friend", "name": "X"},
        {"kind": "company", "name": "X", "email": "pas-un-mail"},
    ]
    for body in bad:
        assert c.post("/crm/clients", json=body).status_code == 422, body


def test_contacts_sites_and_notes(make_client: Factory, outbox: Outbox, db: Session) -> None:
    c = crm_company(make_client, outbox, db)
    client = new_client(c, "Résidence Les Tilleuls")
    boss = c.post(
        f"/crm/clients/{client}/contacts",
        json={"name": "Marie Durand", "role": "Gestionnaire", "email": "marie@exemple.fr"},
    )
    assert boss.status_code == 201, boss.text
    clerk = c.post(f"/crm/clients/{client}/contacts", json={"name": "Paul Martin"}).json()
    site = c.post(
        f"/crm/clients/{client}/sites",
        json={"name": "Bâtiment A", "address_line": "3 rue des Tilleuls", "city": "Lyon"},
    )
    assert site.status_code == 201, site.text
    first = c.post(f"/crm/clients/{client}/notes", json={"body": "Appelé pour la vitrerie."})
    assert first.status_code == 201
    c.post(f"/crm/clients/{client}/notes", json={"body": "Rendez-vous le 12."})

    res = c.put(f"/crm/contacts/{clerk['id']}", json={"name": "Paul Martin", "role": "Comptable"})
    assert res.status_code == 200 and res.json()["role"] == "Comptable"
    assert c.delete(f"/crm/contacts/{boss.json()['id']}").status_code == 204
    out = c.get(f"/crm/clients/{client}").json()
    assert [p["name"] for p in out["contacts"]] == ["Paul Martin"]
    assert [s["name"] for s in out["sites"]] == ["Bâtiment A"]
    notes = [h for h in out["history"] if h["kind"] == "note"]
    assert [h["title"] for h in notes] == ["Rendez-vous le 12.", "Appelé pour la vitrerie."]
    assert c.delete(f"/crm/notes/{first.json()['id']}").status_code == 204
    assert len([h for h in c.get(f"/crm/clients/{client}").json()["history"]]) == 1
    # the contact name is searched too
    assert c.get("/crm/clients", params={"q": "paul"}).json()[0]["id"] == client


def test_a_client_is_changed(make_client: Factory, outbox: Outbox, db: Session) -> None:
    c = crm_company(make_client, outbox, db)
    client = new_client(c, "Résidence Les Tilleuls")
    res = c.put(
        f"/crm/clients/{client}",
        json={"kind": "public", "name": "Résidence Les Tilleuls", "city": "Villeurbanne"},
    )
    assert res.status_code == 200 and res.json()["city"] == "Villeurbanne"
    assert res.json()["kind"] == "public"


def test_an_archived_client_leaves_the_list(
    make_client: Factory, outbox: Outbox, db: Session
) -> None:
    c = crm_company(make_client, outbox, db)
    client = new_client(c, "Résidence Les Tilleuls")
    assert c.delete(f"/crm/clients/{client}").status_code == 204
    assert c.get("/crm/clients").json() == []
    got = c.get(f"/crm/clients/{client}")
    assert got.status_code == 200 and got.json()["archived_at"] is not None


def test_another_company_sees_no_client(make_client: Factory, outbox: Outbox, db: Session) -> None:
    c1 = crm_company(make_client, outbox, db)
    client = new_client(c1, "Résidence Les Tilleuls", siret=SIRET)
    contact = c1.post(f"/crm/clients/{client}/contacts", json={"name": "Marie"}).json()["id"]
    c2 = crm_company(make_client, outbox, db, n=2)
    assert c2.get(f"/crm/clients/{client}").status_code == 404
    body = {"kind": "company", "name": "Pris"}
    assert c2.put(f"/crm/clients/{client}", json=body).status_code == 404
    assert c2.delete(f"/crm/contacts/{contact}").status_code == 404
    assert c2.post(f"/crm/clients/{client}/notes", json={"body": "x"}).status_code == 404
    assert c2.get("/crm/clients").json() == []
    # the same SIRET is free in another company
    assert c2.post("/crm/clients", json={**body, "siret": SIRET}).status_code == 201


class FakeDirectory:
    def __init__(self) -> None:
        self.mode = "found"

    def lookup_siret(self, siret: str) -> CompanyInfo | None:
        return None

    def search_companies(self, q: str, limit: int = 5) -> list[CompanyInfo]:
        if self.mode == "down":
            raise CompanyLookupUnavailable("down")
        return [
            CompanyInfo(siren="123456789", siret=SIRET, name="NETTOYAGE EXEMPLE", city="LYON"),
            CompanyInfo(siren="987654321", siret="98765432100012", name="NETTOYAGE DU RHÔNE"),
        ]


@pytest.fixture
def directory(make_client: Factory) -> Iterator[FakeDirectory]:
    fake = FakeDirectory()
    app.dependency_overrides[get_company_directory] = lambda: fake
    yield fake
    app.dependency_overrides.pop(get_company_directory, None)


def test_search_by_name(
    make_client: Factory, outbox: Outbox, db: Session, directory: FakeDirectory
) -> None:
    c = crm_company(make_client, outbox, db)
    res = c.get("/crm/companies/search", params={"q": "nettoyage"})
    assert res.status_code == 200
    assert res.json()["available"] is True
    assert [r["name"] for r in res.json()["results"]] == ["NETTOYAGE EXEMPLE", "NETTOYAGE DU RHÔNE"]
    assert c.get("/crm/companies/search", params={"q": "ne"}).status_code == 422
    directory.mode = "down"
    assert c.get("/crm/companies/search", params={"q": "nettoyage"}).json() == {
        "available": False,
        "results": [],
    }


def _xlsx(rows: list[list[object]]) -> bytes:
    wb = Workbook()
    ws = wb.active
    assert ws is not None
    for row in rows:
        ws.append(row)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def _import(c: TestClient, data: bytes, name: str, dry_run: bool = False) -> dict[str, object]:
    res = c.post(
        "/crm/clients/import",
        params={"dry_run": dry_run},
        files={"file": (name, data, "application/octet-stream")},
    )
    assert res.status_code == 200, res.text
    return dict(res.json())


def test_import_clients(make_client: Factory, outbox: Outbox, db: Session) -> None:
    c = crm_company(make_client, outbox, db)
    template = c.get("/crm/clients/template.xlsx")
    assert template.status_code == 200 and template.content.startswith(b"PK")
    new_client(c, "Résidence Les Tilleuls", siret=SIRET)
    data = _xlsx(
        [
            ["Raison sociale", "SIRET", "Contact", "Tél", "Ville", "Type"],
            ["Boulangerie Hélène", None, "Hélène Roux", "06 00 00 00 00", "Lyon", "Particulier"],
            ["Tilleuls (doublon)", SIRET, None, None, "Lyon", None],
            ["boulangerie helene", None, None, None, "Lyon", None],
            [None, None, "sans nom", None, None, None],
        ]
    )
    dry = _import(c, data, "clients.xlsx", dry_run=True)
    assert dry["created"] == 0 and len(c.get("/crm/clients").json()) == 1
    report = _import(c, data, "clients.xlsx")
    assert report["created"] == 1
    skipped = report["skipped"]
    assert isinstance(skipped, list) and [s["row"] for s in skipped] == [3, 4]
    assert "Résidence Les Tilleuls" in skipped[0]["message"]
    errors = report["errors"]
    assert isinstance(errors, list) and [e["row"] for e in errors] == [5]
    names = {i["name"]: i for i in c.get("/crm/clients").json()}
    helene = c.get(f"/crm/clients/{names['Boulangerie Hélène']['id']}").json()
    assert helene["kind"] == "individual" and helene["phone"] == "06 00 00 00 00"
    assert [p["name"] for p in helene["contacts"]] == ["Hélène Roux"]
    # importing the same file again adds nothing
    assert _import(c, data, "clients.xlsx")["created"] == 0


def test_import_a_semicolon_csv_in_windows_1252(
    make_client: Factory, outbox: Outbox, db: Session
) -> None:
    c = crm_company(make_client, outbox, db)
    data = "Nom;Ville;Code postal\nBoulangerie Hélène;Saint-Étienne;42000\n".encode("cp1252")
    assert _import(c, data, "clients.csv")["created"] == 1
    item = c.get("/crm/clients").json()[0]
    assert (item["name"], item["city"]) == ("Boulangerie Hélène", "Saint-Étienne")


def test_a_dossier_buyer_becomes_a_client_once(
    make_client: Factory, outbox: Outbox, db: Session
) -> None:
    c = crm_company(make_client, outbox, db)
    first = c.post(
        "/bids",
        json={
            "title": "Nettoyage des écoles",
            "buyer_name": "Mairie de Saint-Étienne",
            "contact_name": "Service des marchés",
            "contact_email": "marches@exemple.fr",
            "client_address": "Place de l'Hôtel de Ville, 42000 Saint-Étienne",
        },
    ).json()["id"]
    second = c.post(
        "/bids", json={"title": "Vitrerie", "buyer_name": " mairie de saint etienne"}
    ).json()["id"]
    consultation = c.post(
        "/bids", json={"kind": "consultation", "title": "Bureaux", "buyer_name": "Bati Plus"}
    ).json()["id"]

    clients = [ensure_bid_client(db, db.get_one(Bid, uuid.UUID(b))) for b in (first, second)]
    other = ensure_bid_client(db, db.get_one(Bid, uuid.UUID(consultation)))
    db.commit()
    assert clients[0].id == clients[1].id and clients[0].kind == "public"
    assert other.kind == "company" and other.id != clients[0].id
    assert db.get_one(Bid, uuid.UUID(first)).client_id == clients[0].id
    out = c.get(f"/crm/clients/{clients[0].id}").json()
    assert out["address_line"] == "Place de l'Hôtel de Ville, 42000 Saint-Étienne"
    assert [p["email"] for p in out["contacts"]] == ["marches@exemple.fr"]
    assert sorted(h["title"] for h in out["history"] if h["kind"] == "bid") == [
        "Nettoyage des écoles",
        "Vitrerie",
    ]
    # asked again, nothing is created twice
    assert ensure_bid_client(db, db.get_one(Bid, uuid.UUID(first))).id == clients[0].id
    assert len(c.get("/crm/clients").json()) == 2


def test_the_money_of_each_client(
    make_client: Factory, outbox: Outbox, db: Session, queue: FakeQueue
) -> None:
    c = crm_company(make_client, outbox, db)
    billing_ready(c)
    cl = invoice_client(c)
    issued(c, new_invoice(c, cl))
    cancelled = issued(c, new_invoice(c, cl))
    assert c.post(f"/crm/invoices/{cancelled['id']}/cancel").status_code == 201  # its credit note
    new_invoice(c, cl)  # a draft counts nowhere
    other = new_client(c, "Boulangerie Hélène")
    rows = {r["id"]: r for r in c.get("/crm/clients").json()}
    assert (rows[cl]["invoiced_12m_ht_cents"], rows[cl]["to_collect_ttc_cents"]) == (
        15_000,
        17_500,
    )
    assert (rows[other]["invoiced_12m_ht_cents"], rows[other]["to_collect_ttc_cents"]) == (0, 0)
