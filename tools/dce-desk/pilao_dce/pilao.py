"""Pilao's own side: the list to take, the files sent in parts, « DCE complet »."""

import asyncio
import ssl
from collections.abc import AsyncIterator, Callable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Self
from urllib.parse import urlsplit

import httpx

from pilao_dce import VERSION

ADDRESS = "https://app.pilao.pro/api"


class Refused(Exception):
    """Pilao says no, and why (in French, shown as is)."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code, self.message = code, message


class BadKey(Refused):
    pass


@dataclass(frozen=True)
class Notice:
    id: str
    title: str
    buyer_name: str | None
    reference: str | None
    deadline_at: str | None
    platform: str
    site: str
    home_only: bool
    page_url: str | None
    notice_url: str | None
    guide: tuple[str, ...]
    rank: str

    @classmethod
    def read(cls, row: dict[str, Any]) -> Self:
        known = {name: row[name] for name in cls.__dataclass_fields__}
        return cls(**{**known, "guide": tuple(known["guide"])})

    @property
    def url(self) -> str | None:
        """Where to begin: the consultation, else the notice itself."""
        return self.page_url or self.notice_url


@dataclass(frozen=True)
class ToTake:
    trades: list[tuple[str, str]]
    notices: list[Notice]


@dataclass(frozen=True)
class Standing:
    status: str
    checking: int
    files: list[str]
    refused: list[tuple[str, str]]


def web_client() -> httpx.AsyncClient:
    """The certificates of Windows itself: an antivirus that reads the traffic adds its own."""
    return httpx.AsyncClient(
        verify=ssl.create_default_context(), headers={"User-Agent": f"PilaoDCE/{VERSION}"}
    )


class Pilao:
    def __init__(
        self,
        address: str,
        key: str,
        http: httpx.AsyncClient | None = None,
        *,
        pauses: Sequence[float] = (2, 5, 15, 30, 60),
        poll: float = 4,
        on_wait: Callable[[bool], None] = lambda waiting: None,
    ) -> None:
        parts = urlsplit(address)
        if parts.scheme != "https" and parts.hostname not in ("localhost", "127.0.0.1"):
            raise ValueError("L'adresse de Pilao commence par https://")
        self._address = address.rstrip("/")
        self._key = key.strip()
        self._http = http or web_client()
        self._pauses, self._poll = pauses, poll
        self.on_wait = on_wait  # True: no connection, we try again; False: it is back

    async def _ask(self, method: str, path: str, **sent: Any) -> httpx.Response:
        """Until Pilao answers: a cut or a restart of the server only takes time. An error of its
        own (500) that comes back every time is said, the next DCE must not wait for it."""
        tries = 0
        while True:
            try:
                res = await self._http.request(
                    method,
                    f"{self._address}/dce-desk{path}",
                    headers={"Authorization": f"Bearer {self._key}"},
                    timeout=60,
                    **sent,
                )
            except httpx.TransportError:
                res = None
            broken = res is not None and res.status_code == 500 and tries >= len(self._pauses)
            if res is not None and ((res.status_code < 500 and res.status_code != 429) or broken):
                if tries:
                    self.on_wait(False)
                break
            self.on_wait(True)
            await asyncio.sleep(self._pauses[min(tries, len(self._pauses) - 1)])
            tries += 1
        if res.is_success:
            return res
        try:
            error = res.json()["error"]
            code, message = str(error["code"]), str(error["message"])
        except (ValueError, KeyError, TypeError):
            code, message = "unknown", f"Pilao a répondu {res.status_code}."
        raise (BadKey if res.status_code == 401 else Refused)(code, message)

    async def to_take(self, trade: str, days: int = 30) -> ToTake:
        res = await self._ask("GET", "", params={"trade": trade, "days": days})
        body = res.json()
        return ToTake(
            trades=[(t["trade"], t["label"]) for t in body["trades"]],
            notices=[Notice.read(row) for row in body["notices"]],
        )

    async def send(self, notice_id: str, path: Path) -> None:
        """One file. The parts Pilao already has are not sent again."""
        stat = path.stat()
        announced = {
            "name": path.name,
            "size": stat.st_size,
            "modified": int(stat.st_mtime * 1000),
        }
        try:
            start = await self._ask("POST", f"/{notice_id}/uploads", json={"files": [announced]})
        except Refused as no:
            if no.code == "dce_processing":  # sent before a cut, being checked
                return
            raise
        upload = start.json()
        async for number, part in _parts(path, upload["part_bytes"]):
            if number not in upload["received"]:
                await self._ask(
                    "PUT",
                    f"/uploads/{upload['id']}/parts/{number}",
                    content=part,
                )
        await self._ask("POST", f"/uploads/{upload['id']}/complete")

    async def standing(self, notice_id: str) -> Standing:
        body = (await self._ask("GET", f"/{notice_id}")).json()
        return Standing(
            status=body["status"],
            checking=body["checking"],
            files=body["files"],
            refused=[(r["name"], r["reason"]) for r in body["refused"]],
        )

    async def checked(self, notice_id: str) -> Standing:
        """Once the antivirus has seen every file."""
        while (there := await self.standing(notice_id)).checking:
            await asyncio.sleep(self._poll)
        return there

    async def finish(self, notice_id: str) -> None:
        await self._ask("POST", f"/{notice_id}/finish")

    async def skip(self, notice_id: str) -> None:
        await self._ask("POST", f"/{notice_id}/skip")


async def _parts(path: Path, size: int) -> AsyncIterator[tuple[int, bytes]]:
    with path.open("rb") as f:
        number = 0
        while part := await asyncio.to_thread(f.read, size):
            yield number, part
            number += 1
