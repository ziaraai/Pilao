"""The JSON answers leave compressed (ADR-089): a company's quotes weigh 700 KB, 40 once
compressed, and nginx in front does not do it. JSON only: a file is asked for in pieces, whose
sizes would no longer be right, and a spoken answer leaves word by word."""

import gzip

from starlette.datastructures import Headers, MutableHeaders
from starlette.types import ASGIApp, Message, Receive, Scope, Send

FROM_BYTES = 1000  # under one network packet, nothing to gain
LEVEL = 4  # almost as small as the default (9), several times quicker


def _reads_gzip(scope: Scope) -> bool:
    for word in Headers(scope=scope).get("accept-encoding", "").lower().split(","):
        name, _, weight = word.partition(";")
        if name.strip() == "gzip":
            return weight.replace(" ", "") not in ("q=0", "q=0.0", "q=0.00", "q=0.000")
    return False


class CompressMiddleware:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or not _reads_gzip(scope):
            await self.app(scope, receive, send)
            return
        start: Message | None = None

        async def compressed_send(message: Message) -> None:
            nonlocal start
            if message["type"] == "http.response.start":
                start = message  # held back until the size is known
                return
            if start is None or message["type"] != "http.response.body":
                await send(message)
                return
            first, start = start, None
            body = message.get("body", b"")
            headers = MutableHeaders(raw=first["headers"])
            whole = not message.get("more_body") and "content-encoding" not in headers
            json = headers.get("content-type", "").startswith("application/json")
            if whole and json and len(body) >= FROM_BYTES:
                body = gzip.compress(body, LEVEL, mtime=0)
                headers["Content-Encoding"] = "gzip"
                headers["Content-Length"] = str(len(body))
                headers.add_vary_header("Accept-Encoding")
            await send(first)
            await send({**message, "body": body})

        await self.app(scope, receive, compressed_send)
