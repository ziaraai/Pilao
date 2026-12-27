"""The assistant changes a quote or an invoice in draft (ADR-083): its lines, their prices, one
discount, its VAT. The amounts are counted by Pilao; nothing is guessed nor chosen on a doubt."""

from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from tests.api.assistant_helpers import says
from tests.api.crm_helpers import (
    Factory,
    billing_ready,
    crm_company,
    invoice_client,
    issued,
    new_client,
    new_invoice,
)
from tests.api.test_assistant_drafts import PRICES
from tests.api.test_assistant_tools import ALL, offered, talk, use
from tests.api.test_crm_quotes import consultation_quote, lump, new_quote, stage
from tests.api.test_exports import FakeConverter
from tests.api.test_price_right import colleague_of
from tests.conftest import FakeQueue, Outbox

VITRES = {
    "label": "Nettoyage des vitres",
    "unit": "m²",
    "quantity": "120",
    "price_cents": 250,
    "cost_cents": 90,
}
COURANT = {
    "label": "Nettoyage courant",
    "unit": "heure",
    "quantity": "10",
    "price_cents": 2_800,
}


@pytest.fixture
def converter() -> FakeConverter:
    return FakeConverter()


@pytest.fixture
def c(make_client: Factory, outbox: Outbox, db: Session) -> TestClient:
    client = crm_company(make_client, outbox, db, modules=ALL)
    assert client.put("/profile/services", json={"services": PRICES}).status_code == 200
    billing_ready(client)
    return client


def a_quote(c: TestClient, *lines: dict[str, Any], **fields: Any) -> str:
    return str(
        new_quote(c, new_client(c, "Dupont SA"), *(lines or (VITRES, COURANT)), **fields)["id"]
    )


def quote(c: TestClient, quote_id: str) -> dict[str, Any]:
    return dict(c.get(f"/crm/quotes/{quote_id}").json())


def lines(made: dict[str, Any], key: str = "added_lines") -> list[tuple[str, str, str, int]]:
    return [(x["label"], x["quantity"], x["unit"], x["price_cents"]) for x in made[key]]


# ---------- the lines of a quote -----------------------------------------------------------


def test_a_quantity_a_line_more_and_a_line_less(c: TestClient) -> None:
    made = a_quote(c)  # 300 + 280: its files are not made yet, it changes all the same
    changes = [
        {"do": "change", "line": "vitres", "quantity": 150},
        {"do": "add", "service": "remise en état"},
        {"do": "remove", "line": "courant"},
    ]
    out = use(c, "change_lines", what="Dupont", changes=changes)
    assert out["ok"] and out["open"] == f"/crm/devis/{made}", out
    assert lines(quote(c, made)) == [
        ("Nettoyage des vitres", "150", "m²", 250),
        ("Remise en état", "1", "forfait", 95_000),
    ]
    told = out["facts"]["fait"]
    assert "Nettoyage des vitres : 150 m² à 2,50 € (avant : 120 m² à 2,50 €)" in told
    assert "Ajouté : Remise en état : 950,00 € au forfait" in told
    assert "Retiré : Nettoyage courant" in told
    assert told.endswith("Nouveau total : 1 325,00 € HT, 1 590,00 € TTC.")
    assert out["cards"][0]["draft"] is True and out["facts"]["montant_ht"] == "1 325,00 €"
    assert quote(c, made)["added_lines"][0]["cost_cents"] == 90  # its cost stays, for the margin


def test_a_price_is_dictated_raised_or_taken_from_the_list(c: TestClient, db: Session) -> None:
    made = a_quote(c)
    conversation = talk(c)
    says(db, conversation, "les vitres à 3 euros, et l'heure 10 % plus chère")
    changes = [
        {"do": "change", "line": "vitres", "price_euros": 3},
        {"do": "change", "line": "ligne 2", "percent": 10},
    ]
    assert use(c, "change_lines", conversation, what="Dupont", changes=changes)["ok"]
    assert [x[3] for x in lines(quote(c, made))] == [300, 3_080]
    # never a price of the model's own
    invented = [{"do": "change", "line": "vitres", "price_euros": 4.2}]
    out = use(c, "change_lines", conversation, what="Dupont", changes=invented)
    assert not out["ok"] and "Quel prix HT" in str(out["facts"]["a_demander"])
    invented = [{"do": "change", "line": "vitres", "percent": -25}]
    assert not use(c, "change_lines", conversation, what="Dupont", changes=invented)["ok"]
    assert [x[3] for x in lines(quote(c, made))] == [300, 3_080]
    says(db, conversation, "baisse tous les prix de 5 %")
    every = [{"do": "change", "line": "toutes les lignes", "percent": -5}]
    out = use(c, "change_lines", conversation, what="Dupont", changes=every)
    assert [x[3] for x in lines(quote(c, made))] == [285, 2_926]
    assert "2 prix baissés de 5 %" in out["facts"]["fait"]


@pytest.mark.parametrize(
    ("change", "asked"),
    [
        ({"do": "change", "line": "nettoyage", "quantity": 3}, "laquelle"),
        ({"do": "change", "line": "bardage", "quantity": 3}, "aucune ligne"),
        ({"do": "change", "line": "vitres"}, "changer"),
        ({"do": "change", "line": "vitres", "unit": "heure"}, "prix HT par heure"),
        ({"do": "change", "line": "vitres", "unit": "palette"}, "unité"),
        ({"do": "remove", "line": "toutes"}, "supprimer"),
        ({"do": "add", "service": "Bardage", "quantity": 3, "unit": "jour"}, "prix"),
        ({"do": "add"}, "prestation"),
        ({"do": "change", "quantity": 3}, "ligne"),
    ],
)
def test_a_doubt_is_asked_and_nothing_changes(
    c: TestClient, change: dict[str, Any], asked: str
) -> None:
    made = a_quote(c)
    before = lines(quote(c, made))
    good = {"do": "change", "line": "vitres", "quantity": 7}
    out = use(c, "change_lines", what="Dupont", changes=[good, change])
    assert not out["ok"] and asked in str(out["facts"]["a_demander"]), out
    assert lines(quote(c, made)) == before


def test_the_only_line_needs_no_name(c: TestClient) -> None:
    made = a_quote(c, VITRES)
    assert use(c, "change_lines", what="Dupont", changes=[{"do": "change", "quantity": 80}])["ok"]
    assert lines(quote(c, made)) == [("Nettoyage des vitres", "80", "m²", 250)]


# ---------- the discount and the total -----------------------------------------------------


def test_one_discount_that_follows_the_lines(c: TestClient) -> None:
    made = a_quote(c)
    out = use(c, "change_lines", what="Dupont", discount_percent=5)
    assert lines(quote(c, made))[2] == ("Remise 5 %", "1", "forfait", -2_900)
    assert "Remise 5 % : -29,00 €" in out["facts"]["fait"]
    assert quote(c, made)["total_ht_cents"] == 55_100
    changes = [{"do": "change", "line": "vitres", "quantity": 200}]
    out = use(c, "change_lines", what="Dupont", changes=changes)
    assert lines(quote(c, made))[2][3] == -3_900  # 5 % of 500 + 280
    assert "Remise 5 % : -39,00 €" in out["facts"]["fait"]
    use(c, "change_lines", what="Dupont", changes=[{"do": "add", "service": "remise en état"}])
    assert [x[0] for x in lines(quote(c, made))][-1] == "Remise 5 %"  # it stays the last
    out = use(c, "change_lines", what="Dupont", changes=[{"do": "remove", "line": "la remise"}])
    assert "Remise retirée" in out["facts"]["fait"] and len(quote(c, made)["added_lines"]) == 3


def test_a_discount_in_euros_or_the_total_wanted(c: TestClient) -> None:
    made = a_quote(c)  # 580 HT, 696 TTC
    use(c, "change_lines", what="Dupont", discount_euros=30)
    assert quote(c, made)["total_ht_cents"] == 55_000
    out = use(c, "change_lines", what="Dupont", total_euros=500)
    assert quote(c, made)["total_ht_cents"] == 50_000 and len(quote(c, made)["added_lines"]) == 3
    assert "500,00 € HT" in out["facts"]["fait"]
    use(c, "change_lines", what="Dupont", total_euros=540, with_vat=True)
    assert quote(c, made)["total_ttc_cents"] == 54_000
    out = use(c, "change_lines", what="Dupont", total_euros=900)
    assert not out["ok"] and "580,00 €" in str(out["facts"]["a_demander"])  # not without a price
    assert quote(c, made)["total_ttc_cents"] == 54_000


def test_the_rest_of_the_quote(c: TestClient) -> None:
    made = a_quote(c)
    other = new_client(c, "Mairie de Bron")
    out = use(
        c,
        "change_lines",
        what="Dupont",
        vat_percent=10,
        title="Entretien des bureaux",
        validity_days=60,
        global_price=True,
        client="Bron",
    )
    now = quote(c, made)
    assert (now["vat_bp"], now["title"], now["validity_days"]) == (
        1000,
        "Entretien des bureaux",
        60,
    )
    assert (now["global_price"], now["client_id"]) == (True, other)
    assert lines(now) == lines({"added_lines": [VITRES, COURANT]})
    for told in (
        "TVA à 10 %",
        "Entretien des bureaux",
        "60 jours",
        "prix global",
        "Mairie de Bron",
    ):
        assert told in out["facts"]["fait"]
    out = use(c, "change_lines", what="Bron", vat_percent=12)
    assert not out["ok"] and "5,5" in str(out["facts"]["a_demander"])
    assert "changer" in str(use(c, "change_lines", what="Bron")["facts"]["a_demander"])


# ---------- what was sent, what is undone --------------------------------------------------


def test_a_quote_already_sent_waits_for_the_yes(
    c: TestClient, db: Session, queue: FakeQueue, converter: FakeConverter
) -> None:
    made = a_quote(c)
    queue.drain_quotes(converter)
    assert stage(c, made, "sent").status_code == 200
    conversation = talk(c)
    says(db, conversation, "mets 5 % de remise")
    asked = use(c, "change_lines", conversation, what="Dupont", discount_percent=5)
    question = asked["facts"]["a_demander"]
    assert not asked["ok"] and "envoyé" in question and "551,00 €" in question
    assert len(quote(c, made)["added_lines"]) == 2
    says(db, conversation)
    done = use(c, "change_lines", conversation, what="Dupont", discount_percent=5)
    assert done["ok"] and "ancienne version" in done["facts"]["a_savoir"], done
    assert quote(c, made)["total_ht_cents"] == 55_100 and quote(c, made)["stage"] == "sent"


def test_the_last_change_is_undone(c: TestClient) -> None:
    made = a_quote(c)
    first = lines(quote(c, made))
    use(c, "change_lines", what="Dupont", discount_percent=5)
    second = lines(quote(c, made))
    use(c, "change_lines", what="Dupont", changes=[{"do": "remove", "line": "vitres"}])
    out = use(c, "change_lines", what="Dupont", undo=True)
    assert out["ok"] and lines(quote(c, made)) == second, out
    assert out["facts"]["fait"].startswith("Annulé")
    assert use(c, "change_lines", what="Dupont", undo=True)["ok"]
    assert lines(quote(c, made)) == first
    out = use(c, "change_lines", what="Dupont", undo=True)
    assert not out["ok"] and "rien" in str(out["facts"]).lower()


def test_a_change_made_on_the_screen_since_is_not_undone(
    c: TestClient, queue: FakeQueue, converter: FakeConverter
) -> None:
    made = a_quote(c)
    use(c, "change_lines", what="Dupont", discount_percent=5)
    queue.drain_quotes(converter)
    now = quote(c, made)
    body = {"client_id": now["client_id"], "title": "Autre", "lines": [VITRES]}
    assert c.put(f"/crm/quotes/{made}", json=body).status_code == 200
    out = use(c, "change_lines", what="Dupont", undo=True)
    assert not out["ok"] and lines(quote(c, made)) == lines({"added_lines": [VITRES]})


def test_the_same_order_given_twice_by_the_model_is_done_once(c: TestClient, db: Session) -> None:
    made = a_quote(c)
    conversation = talk(c)
    says(db, conversation, "ajoute la remise en état")
    args = {"what": "Dupont", "changes": [{"do": "add", "service": "remise en état"}]}
    one = use(c, "change_lines", conversation, **args)
    two = use(c, "change_lines", conversation, **args)
    assert one["ok"] and two["ok"] and len(quote(c, made)["added_lines"]) == 3
    says(db, conversation, "encore une")  # said again: done again
    assert use(c, "change_lines", conversation, **args)["ok"]
    assert len(quote(c, made)["added_lines"]) == 4


# ---------- a consultation's quote, an invoice ---------------------------------------------


def test_the_quote_of_a_consultation(
    c: TestClient, queue: FakeQueue, converter: FakeConverter
) -> None:
    consultation_quote(c, queue, converter, "Tilleuls")
    out = use(c, "change_lines", what="Tilleuls", kind="quote", discount_percent=10)
    assert out["ok"], out
    made = quote(c, out["cards"][0]["id"])
    assert made["bid_id"] and [x["label"] for x in made["added_lines"]][-1] == "Remise 10 %"
    queue.drain_quotes(converter)
    out = use(c, "change_lines", what="Tilleuls", kind="quote", title="Autre")
    assert not out["ok"] and "consultation" in out["facts"]["probleme"]


def test_the_lines_of_a_draft_invoice(c: TestClient) -> None:
    made = new_invoice(c, invoice_client(c, "Dupont SA"))
    before = c.get(f"/crm/invoices/{made}").json()
    out = use(
        c,
        "change_lines",
        what="Dupont",
        kind="invoice",
        changes=[{"do": "add", "service": "vitres", "quantity": 100}],
        discount_percent=10,
    )
    assert out["ok"] and out["open"] == f"/crm/factures/{made}", out
    now = c.get(f"/crm/invoices/{made}").json()
    added = [(x["label"], x["vat_bp"]) for x in now["lines"][len(before["lines"]) :]]
    # one discount for each VAT rate of the invoice
    assert added == [("Nettoyage des vitres", 2000), ("Remise 10 %", 2000), ("Remise 10 %", 1000)]
    whole = before["total_ht_cents"] + 25_000
    assert now["total_ht_cents"] == whole - round(whole / 10)
    assert use(c, "change_lines", what="Dupont", kind="invoice", undo=True)["ok"]
    assert c.get(f"/crm/invoices/{made}").json()["lines"] == before["lines"]


def test_the_only_draft_of_a_client_is_the_one_changed(
    c: TestClient, queue: FakeQueue, converter: FakeConverter
) -> None:
    sent = a_quote(c)
    client = quote(c, sent)["client_id"]
    queue.drain_quotes(converter)
    assert stage(c, sent, "sent").status_code == 200
    made = new_quote(c, client, VITRES)["id"]
    out = use(c, "change_lines", what="le devis Dupont", discount_percent=10)
    assert out["ok"] and out["open"] == f"/crm/devis/{made}"
    new_quote(c, client, COURANT)  # two drafts: which one
    out = use(c, "change_lines", what="le devis Dupont", discount_percent=20)
    assert not out["ok"] and len(out["facts"]["plusieurs"]) == 3


def test_an_option_is_out_of_the_total(c: TestClient) -> None:
    made = a_quote(c)
    changes = [{"do": "change", "line": "vitres", "option": True}]
    out = use(c, "change_lines", what="Dupont", changes=changes)
    assert "en option" in out["facts"]["fait"] and "en option" in out["facts"]["lignes"][0]
    assert quote(c, made)["total_ht_cents"] == 28_000


def test_no_vat_is_said_never_supposed(c: TestClient, db: Session) -> None:
    made = a_quote(c)
    conversation = talk(c)
    says(db, conversation, "mets 5 % de remise")
    out = use(c, "change_lines", conversation, what="Dupont", discount_percent=5, vat_percent=0)
    assert not out["ok"] and "TVA" in out["facts"]["a_demander"]
    says(db, conversation, "oui, sans TVA")
    out = use(c, "change_lines", conversation, what="Dupont", discount_percent=5, vat_percent=0)
    assert out["ok"] and quote(c, made)["vat_bp"] == 0


def test_an_issued_invoice_never_changes(c: TestClient) -> None:
    made = issued(c, new_invoice(c, invoice_client(c)))
    out = use(c, "change_lines", what=made["number"], discount_percent=10)
    assert not out["ok"] and "avoir" in str(out["facts"]).lower(), out
    assert c.get(f"/crm/invoices/{made['id']}").json()["lines"] == made["lines"]


def test_only_an_account_that_sees_the_prices(
    c: TestClient, make_client: Factory, outbox: Outbox
) -> None:
    made = a_quote(c)
    office = colleague_of(c, make_client, outbox, sees_prices=False)
    assert "change_lines" in offered(c) and "change_lines" not in offered(office)
    assert not use(office, "change_lines", what="Dupont", discount_percent=5)["ok"]
    assert len(quote(c, made)["added_lines"]) == 2


def test_a_discount_never_exceeds_the_quote(c: TestClient) -> None:
    made = a_quote(
        c,
        lump(10_000),
        {"label": "Remise", "unit": "forfait", "quantity": "1", "price_cents": -9_000},
        lump(5_000, "Vitres"),
    )
    out = use(
        c, "change_lines", what="Dupont", changes=[{"do": "remove", "line": "remise en état"}]
    )
    assert not out["ok"] and "remise dépasse" in str(out["facts"]).lower()
    assert len(quote(c, made)["added_lines"]) == 3


# ---------- what a document says besides its lines (ADR-097) ---------------------------------


def test_the_deposit_the_number_and_the_address_of_a_quote(
    c: TestClient, db: Session, queue: FakeQueue, converter: FakeConverter
) -> None:
    made = a_quote(c)
    client = quote(c, made)["client_id"]
    c.post(f"/crm/clients/{client}/sites", json={"name": "Entrepôt", "city": "Bron"})
    conversation = talk(c)
    says(db, conversation, "demande un acompte à Dupont")
    guessed = use(c, "draft_details", conversation, what="Dupont", deposit_percent=30)
    assert not guessed["ok"] and "acompte" in guessed["facts"]["a_demander"]  # never the model's
    says(db, conversation, "30 % d'acompte, numéro EG-118, à l'entrepôt")
    out = use(
        c,
        "draft_details",
        conversation,
        what="Dupont",
        deposit_percent=30,
        number="EG-118",
        address="entrepôt",
    )
    assert out["ok"], out
    now = quote(c, made)
    assert (now["deposit_bp"], now["number"]) == (3000, "EG-118")
    assert now["site_id"] == c.get(f"/crm/clients/{client}").json()["sites"][0]["id"]
    assert lines(now) == lines(quote(c, made)) and len(now["added_lines"]) == 2
    lost = use(c, "draft_details", what="Dupont", address="Siège")
    assert not lost["ok"] and "Entrepôt" in str(lost["facts"]["choix"])
    assert not use(c, "draft_details", what="Dupont", service_code="S1")["ok"]  # an invoice's

    queue.drain_quotes(converter)
    assert stage(c, made, "sent").status_code == 200
    says(db, conversation, "plutôt 20 % d'acompte")
    asked = use(c, "draft_details", conversation, what="Dupont", deposit_percent=20)
    question = asked["facts"]["a_demander"]
    assert not asked["ok"] and "envoyé" in question and "acompte de 20 %" in question, asked
    says(db, conversation)
    assert use(c, "draft_details", conversation, what="Dupont", deposit_percent=20)["ok"]
    assert quote(c, made)["deposit_bp"] == 2000


def test_what_a_public_client_wants_on_the_invoice(c: TestClient) -> None:
    made = new_invoice(c, invoice_client(c))
    out = use(
        c,
        "draft_details",
        what="Tilleuls",
        kind="invoice",
        engagement_number="E-2026-7",
        service_code="COMPTA",
        note="Livré le 3 mai",
    )
    assert out["ok"], out
    now = c.get(f"/crm/invoices/{made}").json()
    assert (now["engagement_number"], now["service_code"]) == ("E-2026-7", "COMPTA")
    assert now["note"] == "Livré le 3 mai"
    assert not use(c, "draft_details", what="Dupont", kind="invoice", deposit_percent=30)["ok"]
