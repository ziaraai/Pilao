"""The memoir read chapter by chapter (ADR-106): what is still to see, what the company said is
right, the change it keeps, the chapter it has read."""

import uuid
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import AuditLog, MemoirSection
from app.domain.memoir_checks import Flag, flag_dicts
from tests.api.helpers import signed_in_client
from tests.api.test_memoir import Factory
from tests.api.test_memoir_comments import (  # noqa: F401 - the model fixture
    DELAY,
    EditorModel,
    ask,
    editor,
    first,
)
from tests.api.test_missing import drafted_bid
from tests.conftest import FakeQueue, Outbox


def flags(section: dict[str, Any], kind: str) -> list[dict[str, Any]]:
    return [f for f in section["flags"] if f["type"] == kind]


def test_a_chapter_read_stays_read_until_its_text_changes(
    make_client: Factory,
    outbox: Outbox,
    queue: FakeQueue,
    editor: EditorModel,  # noqa: F811
    db: Session,
) -> None:
    c = signed_in_client(make_client, outbox)
    _, memoir = drafted_bid(c, queue)
    section = memoir["sections"][0]
    assert section["read"] is False
    url = f"/memoir-sections/{section['id']}"
    old = c.post(f"{url}/read", json={"revision": section["revision"] - 1})
    assert old.status_code == 409 and old.json()["error"]["code"] == "edit_conflict"
    done = c.post(f"{url}/read", json={"revision": section["revision"]})
    assert done.status_code == 200, done.text
    assert [s["read"] for s in done.json()["sections"]] == [True, False]
    # reading changes nothing of the text, nor of its history
    assert done.json()["sections"][0]["revision"] == section["revision"]
    assert db.scalar(select(AuditLog).where(AuditLog.action == "read_chapter")) is not None

    c.put(url, json={"body_md": "Un autre texte.", "base_revision": section["revision"]})
    assert first(c, memoir)["read"] is False


def test_a_chapter_not_written_is_not_read(
    make_client: Factory, outbox: Outbox, queue: FakeQueue, editor: EditorModel  # noqa: F811
) -> None:
    from tests.api.test_memoir_drafting import prepared

    c = signed_in_client(make_client, outbox)
    memoir = prepared(c, queue)
    section = memoir["sections"][0]
    assert section["read"] is False and section["revision"] == 0
    res = c.post(f"/memoir-sections/{section['id']}/read", json={"revision": 0})
    assert res.status_code == 409 and res.json()["error"]["code"] == "memoir_not_generated"


def test_a_figure_the_company_says_is_right_is_not_asked_again(
    make_client: Factory, outbox: Outbox, queue: FakeQueue, editor: EditorModel  # noqa: F811
) -> None:
    c = signed_in_client(make_client, outbox)
    _, memoir = drafted_bid(c, queue)
    section = memoir["sections"][0]
    assert [f["term"] for f in flags(section, "number")] == ["4321"]
    url = f"/memoir-sections/{section['id']}"
    assert c.post(f"{url}/confirm", json={"terms": []}).status_code == 422
    done = c.post(f"{url}/confirm", json={"terms": ["4321"]})
    assert done.status_code == 200, done.text
    after = done.json()["sections"][0]
    assert not flags(after, "number") and len(after["flags"]) == len(section["flags"]) - 1
    assert after["revision"] == section["revision"]
    # the same figure stays right when another passage changes, and when a version comes back
    editor.rewrites("sous 2 heures", "Nous intervenons sous 1 heure sur nos 4321 m².")
    ask(c, after, "Sous 1 heure", "sous 2 heures")
    queue.drain_changes()
    changed = first(c, memoir)
    assert changed["revision"] == after["revision"] + 1 and not flags(changed, "number")
    c.post(f"/memoir-comments/{changed['comments'][0]['id']}/undo")
    assert not flags(first(c, memoir), "number")


def test_the_same_doubt_is_asked_once_and_answered_everywhere(
    make_client: Factory,
    outbox: Outbox,
    queue: FakeQueue,
    editor: EditorModel,  # noqa: F811
    db: Session,
) -> None:
    c = signed_in_client(make_client, outbox)
    _, memoir = drafted_bid(c, queue)
    ids = [s["id"] for s in memoir["sections"]]
    assert len(ids) == 2
    rows = [db.get_one(MemoirSection, uuid.UUID(i)) for i in ids]
    mine = Flag("name", "Delta — absent de vos données : Par le hall Delta.", "Delta")
    also = Flag("number", "4321 — absent de vos données : Nos 4321 clients.", "4321")
    rows[0].flags = [*rows[0].flags, *flag_dicts([mine])]
    rows[1].flags = flag_dicts([mine, also])
    db.commit()

    first_one, second = c.get(f"/memoirs/{memoir['id']}").json()["sections"]
    assert [f["term"] for f in flags(first_one, "name")] == ["Delta"]
    assert not flags(second, "name")  # asked once
    assert [f["term"] for f in flags(second, "number")] == ["4321"]  # 4321 clients, not m²

    done = c.post(f"/memoir-sections/{ids[0]}/confirm", json={"terms": ["Delta", "4321"]})
    assert done.status_code == 200, done.text
    first_one, second = done.json()["sections"]
    assert not flags(first_one, "name") and not flags(second, "name")
    assert [f["term"] for f in flags(second, "number")] == ["4321"]


def test_each_point_carries_the_key_it_is_answered_with(
    make_client: Factory, outbox: Outbox, queue: FakeQueue, editor: EditorModel  # noqa: F811
) -> None:
    c = signed_in_client(make_client, outbox)
    bid, memoir = drafted_bid(c, queue)
    section = memoir["sections"][0]
    missing = flags(section, "to_complete")[0]
    promise = next(f for f in flags(section, "commitment") if f["term"] == DELAY)
    assert flags(section, "number")[0]["key"] is None
    rows = c.get(f"/bids/{bid}/to-fill").json()["rows"]
    assert any(missing["key"] in r["markers"] for r in rows)
    assert any(promise["key"] == r["key"] and r["state"] == "ask" for r in rows)
    accepted = c.post(f"/bids/{bid}/to-fill/accept", json={"keys": [promise["key"]]})
    assert accepted.status_code == 200, accepted.text
    assert not [f for f in flags(first(c, memoir), "commitment") if f["term"] == DELAY]


def test_a_promise_without_a_figure_is_not_a_point(
    make_client: Factory, outbox: Outbox, queue: FakeQueue, editor: EditorModel  # noqa: F811
) -> None:
    c = signed_in_client(make_client, outbox)
    _, memoir = drafted_bid(c, queue)
    section = memoir["sections"][0]
    body = "Nous garantissons un site propre."
    after = c.put(
        f"/memoir-sections/{section['id']}",
        json={"body_md": body, "base_revision": section["revision"]},
    ).json()["sections"][0]
    assert [f["key"] for f in flags(after, "commitment")] == [None]


def test_a_change_shows_the_words_before_and_is_kept(
    make_client: Factory,
    outbox: Outbox,
    queue: FakeQueue,
    editor: EditorModel,  # noqa: F811
    db: Session,
) -> None:
    c = signed_in_client(make_client, outbox)
    _, memoir = drafted_bid(c, queue)
    editor.rewrites("sous 2 heures", "Nous intervenons sous 1 heure.")
    working = ask(c, memoir["sections"][0], "Sous 1 heure", "sous 2 heures")
    assert working["comments"][0]["old_text"] == [] and working["comments"][0]["kept"] is False
    comment_id = working["comments"][0]["id"]
    early = c.post(f"/memoir-comments/{comment_id}/keep")
    assert early.status_code == 409 and early.json()["error"]["code"] == "nothing_to_keep"
    queue.drain_changes()
    comment = first(c, memoir)["comments"][0]
    assert comment["old_text"] == [DELAY]
    assert comment["new_text"] == ["Nous intervenons sous 1 heure."]
    kept = c.post(f"/memoir-comments/{comment_id}/keep")
    assert kept.status_code == 200, kept.text
    comment = kept.json()["sections"][0]["comments"][0]
    assert comment["kept"] is True and comment["can_undo"] is True
    # taken back later, it is no longer kept
    undone = c.post(f"/memoir-comments/{comment_id}/undo").json()["sections"][0]["comments"][0]
    assert undone["undone"] is True
    again = c.post(f"/memoir-comments/{comment_id}/keep")
    assert again.json()["error"]["code"] == "nothing_to_keep"


def test_reading_the_chapter_or_drafting_it_again_settles_its_changes(
    make_client: Factory,
    outbox: Outbox,
    queue: FakeQueue,
    editor: EditorModel,  # noqa: F811
    db: Session,
) -> None:
    c = signed_in_client(make_client, outbox)
    _, memoir = drafted_bid(c, queue)
    section = memoir["sections"][0]
    editor.rewrites("sous 2 heures", "Nous intervenons sous 1 heure.")
    ask(c, section, "Sous 1 heure", "sous 2 heures")
    queue.drain_changes()
    now = first(c, memoir)
    assert now["comments"][0]["kept"] is False
    read = c.post(f"/memoir-sections/{section['id']}/read", json={"revision": now["revision"]})
    assert read.json()["sections"][0]["comments"][0]["kept"] is True

    editor.rewrites("sous 1 heure", "Nous intervenons sous 3 heures.")
    ask(c, first(c, memoir), "Sous 3 heures", "sous 1 heure")
    queue.drain_changes()
    assert [x["kept"] for x in first(c, memoir)["comments"]].count(False) == 1
    again = c.post(f"/memoir-sections/{section['id']}/regenerate", json={"instruction": "Court"})
    assert again.status_code == 202, again.text
    assert all(x["kept"] for x in first(c, memoir)["comments"])


def test_another_company_never_reaches_them(
    make_client: Factory, outbox: Outbox, queue: FakeQueue, editor: EditorModel  # noqa: F811
) -> None:
    c = signed_in_client(make_client, outbox)
    _, memoir = drafted_bid(c, queue)
    section = memoir["sections"][0]
    editor.rewrites("sous 2 heures", "Sous 1 heure.")
    comment = ask(c, section, "Sous 1 heure", "sous 2 heures")["comments"][0]
    queue.drain_changes()
    other = signed_in_client(make_client, outbox, n=2)
    url = f"/memoir-sections/{section['id']}"
    assert other.post(f"{url}/read", json={"revision": 1}).status_code == 404
    assert other.post(f"{url}/confirm", json={"terms": ["4321"]}).status_code == 404
    assert other.post(f"/memoir-comments/{comment['id']}/keep").status_code == 404
