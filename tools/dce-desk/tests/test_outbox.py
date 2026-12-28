"""The files on their way to Pilao: nothing is lost by a cut or a closed program."""

import asyncio
import json
from pathlib import Path

import pytest

from pilao_dce.outbox import Outbox, Parcel
from pilao_dce.pilao import BadKey, Notice, Pilao
from tests.fake_pilao import KEY, FakePilao, a_notice

ID = a_notice()["id"]


@pytest.fixture
def server() -> FakePilao:
    return FakePilao()


def pilao(server: FakePilao, key: str = KEY) -> Pilao:
    return Pilao("https://app.pilao.pro/api", key, server.client(), pauses=(0.0,), poll=0.0)


def parcel(root: Path, complete: bool = True, **files: bytes) -> Parcel:
    found = Parcel.open(root, Notice.read(a_notice()))
    for name, data in files.items():
        (found.folder / f"{name}.pdf").write_bytes(data)
    found.close(complete)
    return found


async def emptied(outbox: Outbox) -> None:
    async with asyncio.timeout(5):
        await outbox.run(until_empty=True)


async def test_the_list_is_read(server: FakePilao) -> None:
    server.notices = [a_notice(1), a_notice(2, page_url=None)]
    found = await pilao(server).to_take("cleaning")
    assert [n.title for n in found.notices] == ["Nettoyage 1", "Nettoyage 2"]
    assert found.trades == [("cleaning", "Nettoyage"), ("works", "BTP")]
    assert found.notices[1].page_url is None


async def test_files_are_sent_then_the_dce_is_given(server: FakePilao, tmp_path: Path) -> None:
    big = bytes(range(200))
    sent = parcel(tmp_path, RC=b"%PDF rc", CCTP=big)
    server.checks = 2  # the antivirus takes its time
    outbox = Outbox(tmp_path, pilao(server))
    outbox.add(sent)
    await emptied(outbox)
    assert server.files[ID] == {"RC.pdf": b"%PDF rc", "CCTP.pdf": big}
    assert server.finished == [ID]
    assert Parcel.load(sent.folder).state == "given"


async def test_an_unsure_dce_stays_a_draft(server: FakePilao, tmp_path: Path) -> None:
    outbox = Outbox(tmp_path, pilao(server))
    outbox.add(parcel(tmp_path, complete=False, RC=b"%PDF rc"))
    await emptied(outbox)
    assert server.files[ID] and server.finished == []
    assert outbox.parcels[0].state == "draft"


async def test_a_cut_goes_on_where_it_stopped(server: FakePilao, tmp_path: Path) -> None:
    outbox = Outbox(tmp_path, pilao(server))
    outbox.add(parcel(tmp_path, RC=bytes(95)))
    server.cuts = 3
    await emptied(outbox)
    assert server.finished == [ID]
    assert server.parts == 10  # no part twice


async def test_a_closed_program_goes_on_at_the_next_start(
    server: FakePilao, tmp_path: Path
) -> None:
    left = parcel(tmp_path, RC=b"%PDF rc", CCTP=b"%PDF cctp")
    left.sent.append("CCTP.pdf")
    left.save()
    done = Parcel.open(tmp_path, Notice.read(a_notice(2)))
    done.state = "given"
    done.save()
    (tmp_path / "Mes notes").mkdir()  # a folder of the person's
    outbox = Outbox(tmp_path, pilao(server))
    outbox.recover()
    assert [p.title for p in outbox.parcels] == ["Nettoyage 1"]
    await emptied(outbox)
    assert list(server.files[ID]) == ["RC.pdf"] and server.finished == [ID]


async def test_a_notice_left_open_is_not_sent_at_the_next_start(
    server: FakePilao, tmp_path: Path
) -> None:
    """Closed in the middle of the downloads: what is there may be half of the DCE."""
    half = Parcel.open(tmp_path, Notice.read(a_notice()))
    (half.folder / "RC.pdf").write_bytes(b"%PDF rc")
    outbox = Outbox(tmp_path, pilao(server))
    outbox.recover()
    assert outbox.parcels == []


async def test_a_refused_file_keeps_the_dce_a_draft_and_says_why(
    server: FakePilao, tmp_path: Path
) -> None:
    server.refuse = "RC.pdf"
    outbox = Outbox(tmp_path, pilao(server))
    outbox.add(parcel(tmp_path, RC=b"%PDF rc", CCTP=b"%PDF cctp"))
    await emptied(outbox)
    assert server.finished == []
    assert (outbox.parcels[0].state, outbox.parcels[0].problem) == (
        "refused",
        "RC.pdf : Fichier refusé : virus.",
    )


async def test_a_key_that_no_longer_opens_stops_and_loses_nothing(
    server: FakePilao, tmp_path: Path
) -> None:
    outbox = Outbox(tmp_path, pilao(server, "pilao_dce_old"))
    outbox.add(parcel(tmp_path, RC=b"%PDF rc"))
    with pytest.raises(BadKey):
        await emptied(outbox)
    assert outbox.parcels[0].state == "to_send"
    outbox.pilao = pilao(server)
    await emptied(outbox)
    assert server.finished == [ID]


async def test_an_empty_file_and_our_own_are_not_sent(server: FakePilao, tmp_path: Path) -> None:
    outbox = Outbox(tmp_path, pilao(server))
    sent = parcel(tmp_path, RC=b"%PDF rc", VIDE=b"")
    (sent.folder / "_page.html").write_text("<html>")
    outbox.add(sent)
    await emptied(outbox)
    assert list(server.files[ID]) == ["RC.pdf"]


def test_the_same_notice_finds_its_folder_again(tmp_path: Path) -> None:
    first = Parcel.open(tmp_path, Notice.read(a_notice(1)))
    again = Parcel.open(tmp_path, Notice.read(a_notice(1, title="Nettoyage 1 (rectifié)")))
    assert again.folder == first.folder
    twin = Parcel.open(
        tmp_path, Notice.read(a_notice(5, title="Nettoyage 1", buyer_name="Ville 1"))
    )
    assert twin.folder != first.folder  # two notices of the same words


def test_the_note_kept_beside_the_files_holds_no_key(tmp_path: Path) -> None:
    kept = parcel(tmp_path, RC=b"%PDF rc")
    text = (kept.folder / "_pilao.json").read_text("utf-8")
    assert set(json.loads(text)) == {"id", "title", "state", "complete", "sent", "problem", "holds"}


def test_only_a_secure_address() -> None:
    with pytest.raises(ValueError):
        Pilao("http://app.pilao.pro/api", KEY)
    Pilao("http://localhost:8000", KEY)


async def test_a_server_error_is_said_and_never_blocks_the_next_dce(
    server: FakePilao, tmp_path: Path
) -> None:
    server.broken = ID
    outbox = Outbox(tmp_path, pilao(server))
    outbox.add(parcel(tmp_path, RC=b"%PDF rc"))
    second = Parcel.open(tmp_path, Notice.read(a_notice(2)))
    (second.folder / "CCTP.pdf").write_bytes(b"%PDF cctp")
    second.close(complete=True)
    outbox.add(second)
    await emptied(outbox)
    first = outbox.parcels[0]
    assert first.state == "refused" and "500" in (first.problem or "")
    assert second.state == "given"
