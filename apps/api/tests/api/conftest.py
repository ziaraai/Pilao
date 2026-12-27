"""Fixtures shared by the API tests."""

from collections.abc import Iterator

import pytest


@pytest.fixture(autouse=True)
def _fresh_limiters() -> Iterator[None]:
    """The limiters are module-level, and every test comes from the same address: isolate each."""
    from app.routers import auth as client_auth
    from app.routers import client_requests, quote_page
    from app.routers.admin import auth as admin_auth
    from app.services.requests import intake

    limiters = (
        admin_auth._limiter,
        client_auth._password_limiter,
        quote_page._reads,
        quote_page._answers,
        client_requests._reads,
        client_requests._writes,
        client_requests._starts,
        intake._codes,
    )
    for limiter in limiters:
        limiter._hits.clear()
    yield
    for limiter in limiters:
        limiter._hits.clear()
