"""The amounts leave the API empty for an account that does not see the prices (ADR-066).

One mask at the way out rather than one check per screen: every key in ``_cents`` or ``_bp``
(the project's convention for the money and the rates) of a JSON answer becomes null, a route
added tomorrow included. The screens made of prices are closed before (``deps.require_prices``).
"""

import json
import re
from typing import Any

from starlette.types import ASGIApp, Message, Receive, Scope, Send

HIDDEN = "prices_hidden"  # request.state, set once the account is known (deps.get_auth_context)

_AMOUNT = re.compile(r"_(?:cents|bp)$")
# Published by a buyer, or declared by the company to its buyers (DC2, the watch's range).
_DECLARED = frozenset(
    {
        "estimated_amount_cents",
        "published_amount_cents",  # « Qui a gagné avant » (ADR-096)
        "published_yearly_cents",
        "revenue_y1_cents",
        "revenue_y2_cents",
        "revenue_y3_cents",
        "min_amount_cents",
        "max_amount_cents",
    }
)
# The company's references carry their amount in every memoir: « amount_cents » stays there.
_REFERENCES = re.compile(r"^/(?:profile/|memoirs/|bids/[^/]+/memoirs?(?:/|$))")


def mask(value: Any, path: str) -> Any:
    """``value`` (decoded JSON) without the company's amounts; ``path`` is the route called."""
    kept = _DECLARED | {"amount_cents"} if _REFERENCES.match(path) else _DECLARED
    return _mask(value, kept)


def _mask(value: Any, kept: frozenset[str]) -> Any:
    if isinstance(value, dict):
        return {
            k: None if _AMOUNT.search(k) and k not in kept else _mask(v, kept)
            for k, v in value.items()
        }
    if isinstance(value, list):
        return [_mask(v, kept) for v in value]
    return value


class PriceMaskMiddleware:
    """Masks the JSON answers of the requests marked ``prices_hidden``; the others go through
    untouched, without being read."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        state = scope.setdefault("state", {})
        start: Message | None = None
        body = bytearray()

        async def masked_send(message: Message) -> None:
            nonlocal start
            if message["type"] == "http.response.start":
                kind = dict(message.get("headers", [])).get(b"content-type", b"")
                if state.get(HIDDEN) and kind.startswith(b"application/json"):
                    start = message
                    return
            elif message["type"] == "http.response.body" and start is not None:
                body.extend(message.get("body", b""))
                if message.get("more_body"):
                    return
                out = _masked_body(bytes(body), scope.get("path", ""))
                headers = [(k, v) for k, v in start["headers"] if k.lower() != b"content-length"]
                headers.append((b"content-length", str(len(out)).encode()))
                await send({**start, "headers": headers})
                await send({"type": "http.response.body", "body": out})
                return
            await send(message)

        await self.app(scope, receive, masked_send)


def _masked_body(body: bytes, path: str) -> bytes:
    if not body:
        return body
    return json.dumps(mask(json.loads(body), path), ensure_ascii=False, allow_nan=False).encode()
