"""What the API does once, aside, as it starts (ADR-089)."""

import gc
import threading
from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient

from app.ai import llm
from app.core.warm import settle
from app.main import app


@pytest.fixture(autouse=True)
def as_before() -> Iterator[None]:
    yield
    gc.unfreeze()


def test_the_ai_library_is_loaded_when_the_api_starts(monkeypatch: pytest.MonkeyPatch) -> None:
    """Otherwise the first question to the assistant waits for it, two seconds more."""
    loaded = threading.Event()
    monkeypatch.setattr(llm, "warm_up", loaded.set)
    with TestClient(app):
        assert loaded.wait(5)


def test_what_is_loaded_for_good_is_not_looked_through_again() -> None:
    """Python looks through all it holds to free memory: half a second with the AI library,
    during which nobody is answered."""
    gc.unfreeze()
    settle()
    assert gc.get_freeze_count() > 10_000
    kept = [[] for _ in range(10)]
    assert all(gc.is_tracked(k) for k in kept)  # what comes after is still freed as before
