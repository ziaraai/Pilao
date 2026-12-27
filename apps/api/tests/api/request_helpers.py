"""Helpers of the marketplace's tests (ADR-095)."""

import json
import re
from decimal import Decimal
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ai import llm
from app.core import runtime
from app.core.config import get_settings
from app.db.models import (
    ClientRequest,
    CompanyProfile,
    Organization,
    PlatformSetting,
    PriceService,
    PricingRates,
    ProductivityRate,
    User,
)
from tests.api.crm_helpers import Factory, crm_company
from tests.api.test_exports import FakeConverter
from tests.conftest import FakeQueue, Outbox

TEXT = (
    "Bonjour, je cherche une entreprise pour le nettoyage de notre école à Saint-Étienne."
    " 12 classes, les couloirs et 3 blocs sanitaires, environ 1 200 m². Tous les soirs après 18 h,"
    " du lundi au vendredi, à partir du 1er mars 2027. Et les vitres deux fois par an."
    " Appelez-moi au 06 12 34 56 78."
)
READ: dict[str, Any] = {
    "covered": True,
    "trade": "nettoyage_locaux",
    "title": "Nettoyage d'une école",
    "postal_code": None,
    "city": "Saint-Étienne",
    "surface": "1 200",
    "details": ["12 classes", "3 blocs sanitaires"],
    "schedule": "le soir après 18 h, du lundi au vendredi",
    "starts_on": "2027-03-01",
    "services": [
        {"label": "Entretien des classes et des sanitaires", "times": 5, "per": "week"},
        {"label": "Vitres", "times": 2, "per": "year"},
    ],
    "question": {"text": "Qui fournit les produits ?", "choices": ["L'entreprise", "Nous"]},
}


class Model:
    """The model: ``reads`` answers the request, ``matches`` a company's prices."""

    def __init__(self) -> None:
        self.reads: dict[str, Any] = READ
        self.matches: Any = {"lines": []}
        self.sent: list[tuple[str, Any]] = []
        self.fail = False

    def __call__(
        self, model: str, messages: list[dict[str, Any]], max_tokens: int | None = None
    ) -> tuple[str, int, int, float]:
        self.sent.append((model, messages[-1]["content"]))
        if self.fail:
            raise llm.LlmProviderError("down")
        reply = self.reads if model == "test/vision" else self.matches
        if callable(reply):
            reply = reply(messages[-1]["content"])
        return json.dumps(reply), 900, 300, 0.002


def use_model(monkeypatch: pytest.MonkeyPatch) -> Model:
    monkeypatch.setattr(get_settings(), "llm_model_vision", "test/vision")
    monkeypatch.setattr(get_settings(), "llm_model_extraction", "test/match")
    fake = Model()
    monkeypatch.setattr(llm, "_call_provider", fake)
    return fake


def setting(db: Session, name: str, value: Any) -> None:
    db.merge(PlatformSetting(key=name, value=value))
    db.commit()
    runtime.invalidate()


def ask(c: TestClient, queue: FakeQueue, text: str = TEXT, **data: Any) -> dict[str, Any]:
    """A request written on the public page, then read: what its page shows."""
    res = c.post("/client-requests", data={"text": text, **data})
    assert res.status_code == 201, res.text
    queue.drain_request_reads()
    token = res.json()["token"]
    return {"token": token, **c.get(f"/client-requests/{token}").json()}


def draft(shown: dict[str, Any], **over: Any) -> dict[str, Any]:
    """What the page sends when the client leaves what Pilao understood, and signs."""
    need = {**shown["need"], "postal_code": "42000", "city": "Saint-Étienne"}
    return {
        "need": {**need, **over.pop("need", {})},
        "priorities": ["price", "experience"],
        "kind": "public",
        "name": "École Jules-Ferry",
        "email": "direction@ecole.fr",
        "phone": "04 77 00 00 00",
        "address_line": "4 rue Jules-Ferry",
        **over,
    }


def code_of(outbox: Outbox) -> str:
    found = re.search(r"\b(\d{6})\b", outbox.sent[-1].body)
    assert found is not None
    return found.group(1)


def opened(c: TestClient, queue: FakeQueue, outbox: Outbox, **over: Any) -> str:
    """A request sent to the companies: its token."""
    shown = ask(c, queue)
    token = str(shown["token"])
    res = c.post(f"/client-requests/{token}/code", json=draft(shown, **over))
    assert res.status_code == 200, res.text
    res = c.post(f"/client-requests/{token}/confirm", json={"code": code_of(outbox)})
    assert res.status_code == 200, res.text
    assert res.json()["status"] == "open"
    return token


def latest_request(db: Session) -> ClientRequest:
    db.expire_all()
    found = db.scalars(select(ClientRequest).order_by(ClientRequest.created_at.desc())).first()
    assert found is not None
    return found


# ---------- the companies --------------------------------------------------------------------

EVERYTHING = ("veille", "reponse", "crm", "demandes")
CADENCE = "Salles de classe"


def cleaner(
    make_client: Factory,
    outbox: Outbox,
    db: Session,
    n: int = 1,
    town: tuple[str, str] = ("42230", "Roche-la-Molière"),
    trades: tuple[str, ...] = ("nettoyage_locaux",),
    modules: tuple[str, ...] = EVERYTHING,
    priced: bool = True,
) -> TestClient:
    """A cleaning company signed in; ``priced``: with a rate, a cadence and a price list."""
    c = crm_company(make_client, outbox, db, n, modules)
    org = org_of(db, n)
    org.postal_code, org.city = town
    org.department, org.contact_email = town[0][:2], f"contact{n}@exemple.fr"
    profile = db.scalar(select(CompanyProfile).where(CompanyProfile.org_id == org.id))
    if profile is None:
        profile = CompanyProfile(org_id=org.id)
        db.add(profile)
    profile.trades = list(trades)
    if priced:
        db.add(PricingRates(org_id=org.id, hourly_rate_cents=2400))
        db.add(ProductivityRate(org_id=org.id, name=CADENCE, m2_per_hour=Decimal(300)))
        db.add(PriceService(org_id=org.id, name="Vitrerie", unit="passage", price_cents=18000))
    db.commit()
    return c


def org_of(db: Session, n: int = 1) -> Organization:
    user = db.scalar(select(User).where(User.email == f"user{n}@example.fr"))
    assert user is not None
    return db.get_one(Organization, user.org_id)


# what the model answers for a company of ``cleaner``: its cadence, then its windows
MATCHED = {"lines": [{"id": "1", "cadence": "C1"}, {"id": "2", "service": "P1"}]}


def the_offer(c: TestClient) -> dict[str, Any]:
    """The only request a company has: as its page shows it."""
    items = c.get("/crm/requests").json()["items"]
    assert len(items) == 1, items
    res = c.get(f"/crm/requests/{items[0]['id']}")
    assert res.status_code == 200, res.text
    out: dict[str, Any] = res.json()
    return out


def answer(shown: dict[str, Any], **over: Any) -> dict[str, Any]:
    """« Valider et envoyer » with what Pilao prepared."""
    lines = [
        {k: line[k] for k in ("label", "unit", "quantity", "price_cents")}
        for line in shown["lines"]
    ]
    return {"lines": lines, "starts_on": "2027-03-01", "message": "", **over}


def sent_quote(c: TestClient, queue: FakeQueue, converter: Any = None, **over: Any) -> str:
    """The company validates; its quote is made and leaves: the id of its answer."""
    shown = the_offer(c)
    res = c.post(f"/crm/requests/{shown['id']}/send", json=answer(shown, **over))
    assert res.status_code == 200, res.text
    queue.drain_quotes(converter or FakeConverter())
    return str(shown["id"])
