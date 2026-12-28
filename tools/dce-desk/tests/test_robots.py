"""robots.txt, read on each site: where it says no, or says nothing we can read, no click."""

import httpx
import pytest

from pilao_dce.robots import Robots

PAGE = "https://www.example.fr/mpiaws/index.cfm?IDM=1"


def answering(status: int, text: str = "") -> tuple[Robots, list[str]]:
    asked: list[str] = []

    def answer(request: httpx.Request) -> httpx.Response:
        asked.append(str(request.url))
        if status == 0:
            raise httpx.ConnectError("down")
        return httpx.Response(status, text=text)

    return Robots(httpx.AsyncClient(transport=httpx.MockTransport(answer))), asked


@pytest.mark.parametrize(
    ("status", "text", "allowed"),
    [
        (404, "", True),  # AWS on 2026-12-28
        (200, "User-agent: *\nDisallow:", True),  # e-marchespublics
        (200, "User-agent: *\nDisallow: /", False),  # achatpublic
        (200, "User-agent: *\nDisallow: /mpiaws/", False),
        (200, "User-agent: *\nDisallow: /admin/", True),
        (200, "User-agent: PilaoDCE\nDisallow: /", False),
        (403, "", False),
        (500, "", False),
        (0, "", False),
    ],
)
async def test_what_robots_txt_allows(status: int, text: str, allowed: bool) -> None:
    robots, _ = answering(status, text)
    assert await robots.allow(PAGE) is allowed


async def test_a_site_is_asked_once() -> None:
    robots, asked = answering(404)
    assert await robots.allow(PAGE) and await robots.allow(PAGE + "2")
    assert asked == ["https://www.example.fr/robots.txt"]


async def test_only_web_pages() -> None:
    robots, asked = answering(404)
    assert not await robots.allow("file:///etc/passwd")
    assert asked == []
