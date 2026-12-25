"""OpenRouter's routes that LiteLLM does not carry as they are: the sound (ADR-071) and the
search on the Internet (ADR-088). The key and the choice of providers that keep nothing are
those of every other call."""

from typing import Any

import httpx

from app.ai.routing import provider_choice
from app.core import runtime
from app.core.config import get_settings


class Refused(Exception):
    """The provider's reason, for the journal and the operator."""


def post(http: httpx.Client, path: str, body: dict[str, Any]) -> httpx.Response:
    choice = provider_choice()
    try:
        res = http.post(
            f"{get_settings().openrouter_api_url.rstrip('/')}{path}",
            headers={"Authorization": f"Bearer {runtime.api_key() or ''}"},
            json={**body, **({"provider": choice} if choice else {})},
        )
    except httpx.HTTPError as exc:
        raise Refused(f"injoignable ({type(exc).__name__})") from None
    if res.status_code != 200:
        raise Refused(f"{res.status_code} {_reason(res)}".strip())
    return res


def _reason(res: httpx.Response) -> str:
    try:
        return str(res.json()["error"]["message"])
    except (ValueError, KeyError, TypeError):
        return res.text


def shown(refused: Refused) -> str:
    """The reason, short, and never with the key: on the screen or in the journal."""
    reason, key = str(refused)[:300], runtime.api_key()
    return reason.replace(key, "•••") if key else reason
