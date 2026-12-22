"""The right « voit les prix » (ADR-066): one box per colleague, an administrator always sees."""

from collections.abc import Callable

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import AuditLog
from tests.api.helpers import PASSWORD, signed_in_client
from tests.conftest import Outbox

Factory = Callable[[], TestClient]
MEMBERS = "/organization/members"


def colleague_of(
    admin: TestClient, make_client: Factory, outbox: Outbox, **invitation: object
) -> TestClient:
    """A colleague who joined: invited with the given fields (``sees_prices``, ``role``)."""
    res = admin.post(MEMBERS, json={"email": "bureau@example.fr", **invitation})
    assert res.status_code == 201, res.text
    c = make_client()
    body = {
        "token": outbox.last_token(),
        "full_name": "Sophie Martin",
        "password": PASSWORD,
        "accept_terms": True,
    }
    assert c.post("/auth/invitations/accept", json=body).status_code == 200
    return c


def me(c: TestClient) -> dict:  # type: ignore[type-arg]
    return c.get("/auth/me").json()  # type: ignore[no-any-return]


def test_everyone_sees_the_prices_until_the_box_is_unticked(
    make_client: Factory, outbox: Outbox
) -> None:
    admin = signed_in_client(make_client, outbox, 1)
    assert me(admin)["sees_prices"] is True
    colleague = colleague_of(admin, make_client, outbox)
    assert me(colleague)["sees_prices"] is True
    assert {m["sees_prices"] for m in admin.get(MEMBERS).json()} == {True}


def test_an_invitation_without_the_prices(make_client: Factory, outbox: Outbox) -> None:
    admin = signed_in_client(make_client, outbox, 1)
    colleague = colleague_of(admin, make_client, outbox, sees_prices=False)
    assert me(colleague)["sees_prices"] is False
    listed = {m["email"]: m["sees_prices"] for m in admin.get(MEMBERS).json()}
    assert listed == {"user1@example.fr": True, "bureau@example.fr": False}


def test_an_administrator_ticks_and_unticks_the_box(
    make_client: Factory, outbox: Outbox, db: Session
) -> None:
    admin = signed_in_client(make_client, outbox, 1)
    colleague = colleague_of(admin, make_client, outbox)
    path = f"{MEMBERS}/{me(colleague)['id']}"
    off = admin.patch(path, json={"sees_prices": False})
    assert off.status_code == 200 and off.json()["sees_prices"] is False
    assert off.json()["role"] == "org_member"  # the role is left as it was
    assert me(colleague)["sees_prices"] is False  # from the next request on
    # not by oneself
    assert colleague.patch(path, json={"sees_prices": True}).status_code == 403
    assert admin.patch(path, json={"sees_prices": True}).json()["sees_prices"] is True
    assert me(colleague)["sees_prices"] is True
    rows = db.scalars(
        select(AuditLog).where(AuditLog.action == "set_sees_prices").order_by(AuditLog.at)
    ).all()
    assert [(r.meta or {}).get("sees_prices") for r in rows] == [False, True]
    assert admin.patch(path, json={}).status_code == 422  # nothing to change


def test_an_administrator_always_sees_the_prices(make_client: Factory, outbox: Outbox) -> None:
    admin = signed_in_client(make_client, outbox, 1)
    mine = f"{MEMBERS}/{me(admin)['id']}"
    refused = admin.patch(mine, json={"sees_prices": False})
    assert refused.status_code == 409 and refused.json()["error"]["code"] == "admin_sees_prices"

    colleague = colleague_of(admin, make_client, outbox, sees_prices=False)
    path = f"{MEMBERS}/{me(colleague)['id']}"
    promoted = admin.patch(path, json={"role": "org_admin"}).json()
    assert promoted["sees_prices"] is True and me(colleague)["sees_prices"] is True
    demoted = admin.patch(path, json={"role": "org_member"}).json()  # the box applies again
    assert demoted["sees_prices"] is False and me(colleague)["sees_prices"] is False
    both = admin.patch(path, json={"role": "org_member", "sees_prices": True}).json()
    assert both["sees_prices"] is True


def test_another_company_cannot_touch_the_box(make_client: Factory, outbox: Outbox) -> None:
    admin = signed_in_client(make_client, outbox, 1)
    colleague = colleague_of(admin, make_client, outbox)
    other = signed_in_client(make_client, outbox, 2)
    path = f"{MEMBERS}/{me(colleague)['id']}"
    assert other.patch(path, json={"sees_prices": False}).status_code == 404
    assert me(colleague)["sees_prices"] is True
