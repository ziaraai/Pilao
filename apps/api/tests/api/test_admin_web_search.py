# ruff: noqa: F811 - the fixture of the search, imported
"""Administration: « Recherche sur Internet » (ADR-088): a real search to try it, a switch."""

import httpx
import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ai import web_search
from app.core import runtime
from app.core.config import get_settings
from app.db.models import AiCall, PlatformSetting
from tests.ai.test_web_search import Web, web  # noqa: F401 - the fixture
from tests.api.crm_helpers import Factory
from tests.api.test_admin_accounts import admin, journal
from tests.conftest import FakeOpenRouter

HOME = "/admin/settings/web-search"


def test_it_is_on_at_the_start_and_can_be_switched_off(
    make_client: Factory, db: Session, web: Web
) -> None:
    client, _, _ = admin(make_client, db)
    assert client.get("/admin/settings").json()["web_search"] == {"enabled": True}
    res = client.put(HOME, json={"enabled": False})
    assert (res.status_code, res.json()) == (200, {"enabled": False})
    assert web_search.available() is False
    [line] = journal(db, "setting_changed")
    assert line.meta == {
        "setting": "web_search.enabled",
        "label": "Recherche sur Internet",
        "from": True,
        "to": False,
    }
    assert client.put(HOME, json={"enabled": True}).json() == {"enabled": True}


def test_a_trial_shows_what_a_client_would_get(make_client: Factory, db: Session, web: Web) -> None:
    client, _, _ = admin(make_client, db)
    out = client.post(f"{HOME}/test").json()
    assert out["ok"] is True and out["error"] is None
    assert out["text"] == "6 rue Richard, 42000 Saint-Étienne."
    assert out["sites"] == [
        {"title": "Consulat d'Algérie", "url": "https://annuaire.test/consulat"}
    ]
    assert out["question"] and out["question"] in str(web.asked[0][1]["messages"])
    assert out["cost_eur"] == pytest.approx(0.0077 * get_settings().usd_eur_rate, abs=0.0001)
    [call] = db.scalars(select(AiCall)).all()
    assert (call.org_id, call.task) == (None, "web_search_check")


def test_a_trial_that_fails_says_why(make_client: Factory, db: Session, web: Web) -> None:
    client, _, _ = admin(make_client, db)
    web.other = httpx.Response(404, json={"error": {"message": "No endpoints support tool use"}})
    out = client.post(f"{HOME}/test").json()
    assert (out["ok"], out["text"], out["sites"]) == (False, "", [])
    assert "No endpoints support tool use" in out["error"]
    web.other, web.notes = None, []
    out = client.post(f"{HOME}/test").json()
    assert out["ok"] is False and "aucune page" in out["error"]


def test_a_trial_needs_the_key(
    make_client: Factory, db: Session, web: Web, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(get_settings(), "openrouter_api_key", "")
    client, _, _ = admin(make_client, db)
    out = client.post(f"{HOME}/test").json()
    assert out["ok"] is False and "clé OpenRouter" in out["error"]
    assert web.asked == []


def test_another_model_is_kept_only_if_it_searches(
    make_client: Factory, db: Session, web: Web, openrouter: FakeOpenRouter
) -> None:
    client, _, _ = admin(make_client, db)
    web.notes = []  # it answered from memory: it does not search
    res = client.put("/admin/settings/models/web_search", json={"model_id": "acme/small"})
    assert res.status_code == 422
    assert "aucune page" in res.json()["error"]["message"]
    assert db.scalars(select(PlatformSetting)).all() == []
    web.notes = [{"type": "url_citation", "url_citation": {"url": "https://a.test/", "title": "A"}}]
    res = client.put("/admin/settings/models/web_search", json={"model_id": "acme/small"})
    assert res.status_code == 200, res.text
    assert runtime.model_for_task("web_search") == "openrouter/acme/small"
    assert web.asked[-1][1]["model"] == "acme/small"


def test_only_the_operator(make_client: Factory, db: Session, web: Web) -> None:
    stranger = make_client()
    assert stranger.put(HOME, json={"enabled": False}).status_code == 401
    assert stranger.post(f"{HOME}/test").status_code == 401
