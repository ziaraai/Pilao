"""The lists of a company weigh hundreds of kilobytes in JSON: they leave compressed (ADR-089).
Files never do: the reader asks for them in pieces."""

import gzip
import json
import threading

import pytest
from fastapi import FastAPI
from fastapi.responses import JSONResponse, Response, StreamingResponse
from fastapi.testclient import TestClient

from app.ai import llm
from app.core.compress import CompressMiddleware
from app.main import app

ROWS = [{"number": f"D-2026-{n:04}", "title": "Entretien des bureaux"} for n in range(200)]


@pytest.fixture
def c() -> TestClient:
    small = FastAPI()
    small.add_middleware(CompressMiddleware)

    @small.get("/list")
    def rows() -> JSONResponse:
        return JSONResponse(ROWS, headers={"Vary": "Origin"})

    @small.get("/one")
    def one() -> dict[str, str]:
        return {"title": "Entretien"}

    @small.get("/file")
    def file() -> Response:
        head = {"Content-Range": "bytes 0-4999/9000", "Accept-Ranges": "bytes"}
        return Response(b"%PDF" * 1250, 206, head, media_type="application/pdf")

    @small.get("/said")
    def said() -> StreamingResponse:
        return StreamingResponse(iter([b"data: un\n\n"] * 400), media_type="text/event-stream")

    return TestClient(small)


def test_a_list_leaves_compressed(c: TestClient) -> None:
    with c.stream("GET", "/list", headers={"Accept-Encoding": "gzip, deflate, br"}) as res:
        sent = b"".join(res.iter_raw())
    assert res.headers["content-encoding"] == "gzip"
    assert int(res.headers["content-length"]) == len(sent) < len(json.dumps(ROWS)) / 5
    assert json.loads(gzip.decompress(sent)) == ROWS
    assert res.headers["vary"] == "Origin, Accept-Encoding"


@pytest.mark.parametrize("accepted", ["", "br", "gzip;q=0"])
def test_a_client_that_cannot_read_it_gets_it_plain(c: TestClient, accepted: str) -> None:
    res = c.get("/list", headers={"Accept-Encoding": accepted})
    assert "content-encoding" not in res.headers and res.json() == ROWS


def test_files_pieces_of_files_streams_and_small_answers_leave_as_they_are(c: TestClient) -> None:
    for path in ("/file", "/said", "/one"):
        res = c.get(path, headers={"Accept-Encoding": "gzip"})
        assert "content-encoding" not in res.headers, path
    assert c.get("/file").headers["content-length"] == "5000"


def test_the_api_compresses_what_it_answers() -> None:
    res = TestClient(app).get("/openapi.json", headers={"Accept-Encoding": "gzip"})
    assert res.headers["content-encoding"] == "gzip" and "/crm/quotes" in res.json()["paths"]


def test_the_ai_library_is_loaded_when_the_api_starts(monkeypatch: pytest.MonkeyPatch) -> None:
    """Otherwise the first question to the assistant waits for it, two seconds more."""
    loaded = threading.Event()
    monkeypatch.setattr(llm, "warm_up", loaded.set)
    with TestClient(app):
        assert loaded.wait(5)
