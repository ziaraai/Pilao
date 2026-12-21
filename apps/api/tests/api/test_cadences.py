"""« Mes cadences » (ADR-062): the company's own m² per hour, by type of room."""

from collections.abc import Callable

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from tests.api.helpers import signed_in_client
from tests.api.test_modules import set_modules
from tests.conftest import Outbox

Factory = Callable[[], TestClient]
URL = "/profile/cadences"
TWO = [
    {"name": " Salles de  sport ", "m2_per_hour": "600"},
    {"name": "Sanitaires", "m2_per_hour": 80.5},
]


def test_the_list_is_replaced_and_kept_in_order(make_client: Factory, outbox: Outbox) -> None:
    c = signed_in_client(make_client, outbox)
    assert c.get(URL).json() == []
    saved = [
        {"name": "Salles de sport", "m2_per_hour": "600"},
        {"name": "Sanitaires", "m2_per_hour": "80.5"},
    ]
    res = c.put(URL, json={"cadences": TWO})
    assert res.status_code == 200, res.text
    assert res.json() == saved and c.get(URL).json() == saved
    assert c.put(URL, json={"cadences": TWO[1:]}).json() == saved[1:]
    assert c.put(URL, json={"cadences": []}).json() == []


@pytest.mark.parametrize(
    "rows",
    [
        [{"name": "Bureaux", "m2_per_hour": 0}],
        [{"name": "Bureaux", "m2_per_hour": 100_001}],
        [{"name": "Bureaux", "m2_per_hour": "80.555"}],
        [{"name": "  ", "m2_per_hour": 80}],
        [{"name": "x" * 81, "m2_per_hour": 80}],
        [{"name": f"Local {i}", "m2_per_hour": 80} for i in range(61)],
    ],
)
def test_bad_lists_are_refused(
    make_client: Factory, outbox: Outbox, rows: list[dict[str, object]]
) -> None:
    c = signed_in_client(make_client, outbox)
    assert c.put(URL, json={"cadences": rows}).status_code == 422
    assert c.get(URL).json() == []


def test_one_name_once(make_client: Factory, outbox: Outbox) -> None:
    c = signed_in_client(make_client, outbox)
    twice = [{"name": "Vestiaires été", "m2_per_hour": 80},
             {"name": "vestiaires  ETE", "m2_per_hour": 90}]  # fmt: skip
    res = c.put(URL, json={"cadences": twice})
    assert (res.status_code, res.json()["error"]["code"]) == (422, "duplicate_cadence")
    assert "Vestiaires été" in res.json()["error"]["message"]


def test_add_from_a_dossier(make_client: Factory, outbox: Outbox) -> None:
    c = signed_in_client(make_client, outbox)
    c.put(URL, json={"cadences": TWO})
    more = [{"name": "SANITAIRES", "m2_per_hour": 90}, {"name": "Bureaux", "m2_per_hour": 250}]
    res = c.post(URL, json={"cadences": more})
    assert res.status_code == 200, res.text
    assert res.json() == [
        {"name": "Salles de sport", "m2_per_hour": "600"},
        {"name": "Sanitaires", "m2_per_hour": "90"},  # corrected in place, its name kept
        {"name": "Bureaux", "m2_per_hour": "250"},
    ]
    c.put(URL, json={"cadences": [{"name": f"L{i}", "m2_per_hour": 80} for i in range(60)]})
    full = c.post(URL, json={"cadences": more[1:]})
    assert (full.status_code, full.json()["error"]["code"]) == (422, "cadences_full")
    assert c.post(URL, json={"cadences": [{"name": "l3", "m2_per_hour": 1}]}).status_code == 200


def test_each_company_has_its_own(make_client: Factory, outbox: Outbox) -> None:
    a = signed_in_client(make_client, outbox)
    a.put(URL, json={"cadences": TWO})
    b = signed_in_client(make_client, outbox, 2)
    assert b.get(URL).json() == []
    b.put(URL, json={"cadences": []})
    assert len(a.get(URL).json()) == 2


def test_the_module_opens_it(make_client: Factory, outbox: Outbox, db: Session) -> None:
    c = signed_in_client(make_client, outbox)
    set_modules(db, "user1@example.fr", ["veille", "crm"])
    assert c.get(URL).status_code == 403
    assert make_client().get(URL).status_code == 401
