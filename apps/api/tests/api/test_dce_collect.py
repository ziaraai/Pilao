"""« Tous les DCE » (ADR-063): the robot's chain, one DCE per job, with a fake robot."""

import io
import uuid
import zipfile
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core import runtime
from app.db.models import Job, PlatformSetting, Tender, TenderDce, TenderDceFile
from app.integrations.atexo import RobotError, RobotUnavailable
from app.integrations.boamp import BoampUnavailable
from app.services import dce_collect as svc
from app.services.admin import dce_library
from tests.api.test_admin_dce_library import PLACE, notice
from tests.conftest import FakeQueue, FakeRobot, FakeScanner, MemoryStorage

NOW = datetime.now(UTC)
MAXIMILIEN = "https://marches.maximilien.fr/entreprise/consultation/{n}?orgAcronyme=x9z"


def begin(db: Session, queue: FakeQueue, hours: float = 9) -> uuid.UUID:
    return svc.start(db, datetime.now(UTC) + timedelta(hours=hours), queue, datetime.now(UTC))


def line(db: Session, tender: Tender) -> TenderDce | None:
    db.expire_all()
    return db.scalar(select(TenderDce).where(TenderDce.tender_id == tender.id))


def job(db: Session, chain: uuid.UUID) -> Job:
    db.expire_all()
    return db.scalars(select(Job).where(Job.kind == svc.JOB_KIND, Job.ref_id == chain)).one()


def drain(queue: FakeQueue, robot: Any, limit: int = 20) -> int:
    steps = 0
    while queue.pending_collects and steps < limit:
        queue.run_collect(robot)
        steps += 1
    return steps


def piece(row: TenderDce, key: str) -> TenderDceFile:
    return TenderDceFile(
        tender_dce_id=row.id, path="RC.pdf", size_bytes=1, kind="rc", storage_key=key
    )


def paths(db: Session, row: TenderDce) -> set[str]:
    return set(db.scalars(select(TenderDceFile.path).where(TenderDceFile.tender_dce_id == row.id)))


def test_the_chain_takes_them_one_by_one(
    db: Session, queue: FakeQueue, storage: MemoryStorage
) -> None:
    late, soon = notice(db, 9, PLACE), notice(db, 6, PLACE)
    notice(db, 1)  # AWS: by hand
    notice(db, 2, PLACE, cpv_codes=["45210000"])  # BTP: off
    notice(db, 4, PLACE, deadline_at=NOW - timedelta(days=1))  # closed
    notice(db, 5, "https://www.marches-publics.gouv.fr/")  # no direct link
    db.commit()
    chain = begin(db, queue)
    robot = FakeRobot()
    queue.run_collect(robot)
    assert line(db, late) is None and job(db, chain).status == "running"
    first = line(db, soon)  # the nearest deadline first
    assert first is not None and (first.status, first.origin) == ("done", "robot")
    assert (first.outcome, first.attempts, first.site) == ("ok", 1, "PLACE")
    assert first.source_url == PLACE.format(n=6)
    inside = zipfile.ZipFile(io.BytesIO(robot.result))
    assert paths(db, first) == set(inside.namelist())  # unpacked (ADR-067)
    assert sorted(storage.objects.values()) == sorted(inside.read(n) for n in inside.namelist())
    assert robot.calls == [("fetch", None)]  # anonymous: no company behind it
    assert queue.gate.calls == [
        ("acquire", "www.marches-publics.gouv.fr"),
        ("wait_gap", "www.marches-publics.gouv.fr"),
        ("release", "www.marches-publics.gouv.fr"),
    ]
    assert drain(queue, robot) == 2  # the second DCE, then nothing left
    second = line(db, late)
    assert second is not None and second.status == "done"
    assert job(db, chain).status == "done" and svc.running(db, datetime.now(UTC)) is None
    assert len(robot.calls) == 2


def test_the_chain_stops_when_the_night_ends(db: Session, queue: FakeQueue) -> None:
    notice(db, 3, PLACE)
    db.commit()
    chain = begin(db, queue, hours=-0.1)
    robot = FakeRobot()
    assert drain(queue, robot) == 1
    assert robot.calls == [] and job(db, chain).status == "done"


def test_the_general_switch_stops_it(db: Session, queue: FakeQueue) -> None:
    notice(db, 3, PLACE)
    db.commit()
    chain = begin(db, queue)
    db.add(PlatformSetting(key="dce_robot.enabled", value=False))
    db.commit()
    runtime.invalidate()
    robot = FakeRobot()
    assert drain(queue, robot) == 1
    assert robot.calls == [] and job(db, chain).status == "done"


def test_what_the_robot_cannot_take_is_left_to_the_hand(
    db: Session, queue: FakeQueue, storage: MemoryStorage
) -> None:
    tender = notice(db, 3, PLACE)
    db.commit()
    begin(db, queue)
    drain(queue, FakeRobot(result=RobotError("captcha")))
    failed = line(db, tender)
    assert failed is not None and (failed.status, failed.outcome) == ("error", "captcha")
    page = dce_library.library(db, "cleaning", 30, datetime.now(UTC), False, storage)
    assert [r.message for r in page.manual] == [
        "Cette plateforme demande une vérification humaine."
    ]
    begin(db, queue)
    robot = FakeRobot()
    drain(queue, robot)
    assert robot.calls == []  # it does not insist


def test_a_site_that_does_not_answer_gets_three_evenings(
    db: Session, queue: FakeQueue, storage: MemoryStorage
) -> None:
    tender = notice(db, 3, PLACE)
    db.commit()
    for evening in (1, 2, 3):
        begin(db, queue)
        assert drain(queue, FakeRobot(result=RobotUnavailable())) == 2  # once an evening
        seen = line(db, tender)
        assert seen is not None and (seen.status, seen.attempts) == ("error", evening)
        assert seen.outcome == "unavailable"
        seen.tried_at = datetime.now(UTC) - timedelta(hours=20)
        db.commit()
    begin(db, queue)
    robot = FakeRobot()
    drain(queue, robot)
    assert robot.calls == []
    page = dce_library.library(db, "cleaning", 30, datetime.now(UTC), False, storage)
    assert page.counts["manual"] == 1
    assert page.manual[0].message == "La plateforme ne répond pas. Réessayez plus tard."


def test_a_site_that_is_down_is_left_alone(db: Session, queue: FakeQueue) -> None:
    for n in range(1, 7):
        notice(db, n, PLACE)
    other = notice(db, 20, MAXIMILIEN)
    db.commit()
    begin(db, queue)

    class Down(FakeRobot):
        def fetch(self, src: Any, identity: Any, dest: Any, max_bytes: int) -> Any:
            if src.site == "PLACE":
                self.calls.append(("fetch", src.site))
                raise RobotUnavailable()
            return super().fetch(src, identity, dest, max_bytes)

    robot = Down()
    drain(queue, robot)
    assert robot.calls.count(("fetch", "PLACE")) == svc.SITE_FAILURES
    taken = line(db, other)
    assert taken is not None and taken.status == "done"  # the other sites go on


def test_a_busy_site_waits_and_the_others_go_on(db: Session, queue: FakeQueue) -> None:
    notice(db, 3, PLACE)
    other = notice(db, 5, MAXIMILIEN)
    db.commit()
    begin(db, queue)
    free = queue.gate.acquire
    queue.gate.acquire = lambda host: "maximilien" in host and free(host)  # type: ignore[method-assign]
    robot = FakeRobot()
    queue.run_collect(robot)
    taken = line(db, other)
    assert taken is not None and taken.status == "done"
    queue.run_collect(robot)
    assert len(robot.calls) == 1
    assert queue.pending_collects[0][2] == svc.BUSY_RETRY_SECONDS  # PLACE only is left: later


def test_a_deposit_during_the_robots_work_stays(
    db: Session, queue: FakeQueue, storage: MemoryStorage
) -> None:
    tender = notice(db, 3, PLACE)
    db.commit()
    storage.objects["library/dce/by-hand"] = b"%PDF by hand"

    def by_hand() -> None:
        mine = line(db, tender)
        assert mine is not None and mine.status == "running"
        mine.status, mine.origin = "draft", "manual"  # its first file, sent from the page
        db.add(piece(mine, "library/dce/by-hand"))
        db.commit()

    begin(db, queue)
    drain(queue, FakeRobot(on_fetch=by_hand))
    kept = line(db, tender)
    assert kept is not None and (kept.status, paths(db, kept)) == ("draft", {"RC.pdf"})
    assert list(storage.objects) == ["library/dce/by-hand"]  # the robot's file is dropped


def test_removed_during_the_robots_work(
    db: Session, queue: FakeQueue, storage: MemoryStorage
) -> None:
    tender = notice(db, 3, PLACE)
    db.commit()

    def removed() -> None:
        db.delete(line(db, tender))
        db.commit()

    begin(db, queue)
    queue.run_collect(FakeRobot(on_fetch=removed))
    assert line(db, tender) is None and storage.objects == {}


def test_a_file_that_is_not_a_dce(db: Session, queue: FakeQueue, scanner: FakeScanner) -> None:
    page, down = notice(db, 5, PLACE), notice(db, 6, PLACE)
    db.commit()
    begin(db, queue)
    queue.run_collect(FakeRobot(result=b"<html>erreur</html>"))
    read = line(db, page)
    assert read is not None and (read.status, read.outcome) == ("error", "unreadable")
    scanner.down = True  # not the notice's fault: another evening
    queue.run_collect(FakeRobot())
    later = line(db, down)
    assert later is not None and (later.status, later.outcome) == ("error", "unavailable")


def test_an_unexpected_failure_does_not_stop_the_night(db: Session, queue: FakeQueue) -> None:
    broken, good = notice(db, 5, PLACE), notice(db, 6, PLACE)
    db.commit()
    begin(db, queue)
    queue.run_collect(FakeRobot(result=ValueError("bug")))
    seen = line(db, broken)
    assert seen is not None and (seen.status, seen.outcome) == ("error", "unreadable")
    drain(queue, FakeRobot())
    after = line(db, good)
    assert after is not None and after.status == "done"


def test_one_chain_at_a_time(db: Session, queue: FakeQueue) -> None:
    first = begin(db, queue)
    with pytest.raises(Exception, match="déjà"):
        begin(db, queue)
    svc.start_evening(db, queue)  # the evening's one leaves it alone
    assert len(queue.pending_collects) == 1
    # a chain killed with its worker gives way
    dead = job(db, first)
    dead.started_at = datetime.now(UTC) - 2 * svc.ALIVE
    db.commit()
    assert svc.running(db, datetime.now(UTC)) is None
    second = begin(db, queue)
    assert second != first and job(db, first).status == "done"
    robot = FakeRobot()
    queue.pending_collects.pop(1)
    queue.run_collect(robot)  # the old chain's step does nothing
    assert queue.pending_collects == []


def test_the_evening_runs_until_five(db: Session, queue: FakeQueue) -> None:
    svc.start_evening(db, queue)
    [(_, until, _)] = queue.pending_collects
    end = datetime.fromisoformat(until)
    assert (end.hour, end.minute) == (5, 0) and end > datetime.now(UTC)


def test_the_chain_stops_when_there_is_no_room_left(
    db: Session, queue: FakeQueue, storage: MemoryStorage
) -> None:
    notice(db, 3, PLACE)
    notice(db, 4, PLACE)
    db.commit()
    chain = begin(db, queue)
    robot = FakeRobot()
    queue.run_collect(robot)
    storage.free = 1024**3  # the server's disk is shared with the database
    drain(queue, robot)
    assert len(robot.calls) == 1 and job(db, chain).status == "done"


def test_a_fetch_left_by_a_killed_worker_is_taken_again(db: Session, queue: FakeQueue) -> None:
    fresh, stale = notice(db, 3, PLACE), notice(db, 4, PLACE)
    for tender, age in ((fresh, timedelta(minutes=2)), (stale, timedelta(hours=1))):
        db.add(
            TenderDce(
                tender_id=tender.id,
                status="running",
                attempts=1,
                tried_at=datetime.now(UTC) - age,
            )
        )
    db.commit()
    begin(db, queue)
    drain(queue, FakeRobot())
    one, two = line(db, fresh), line(db, stale)
    assert one is not None and one.status == "running"
    assert two is not None and (two.status, two.attempts) == ("done", 2)


def test_old_files_are_removed(db: Session, storage: MemoryStorage) -> None:
    now = datetime.now(UTC)

    def kept(n: int, deadline: datetime | None, fetched_days: int) -> TenderDce:
        key = f"library/dce/{n}"
        storage.objects[key] = b"x"
        row = TenderDce(
            tender_id=notice(db, n, deadline_at=deadline).id,
            status="done",
            attempts=0,
            fetched_at=now - timedelta(days=fetched_days),
        )
        db.add(row)
        db.flush()
        db.add(piece(row, key))
        return row

    kept(1, now - timedelta(days=31), 40)
    kept(2, now - timedelta(days=29), 95)
    kept(3, None, 91)
    kept(4, None, 89)
    db.commit()
    assert svc.purge(db, storage, now) == 2
    assert set(storage.objects) == {"library/dce/2", "library/dce/4"}
    assert len(db.scalars(select(TenderDce)).all()) == 2


# ---------- the consultation found by its reference --------------------------------------------

HOME = "https://www.marches-publics.gouv.fr"


def test_a_notice_with_only_the_home_page_is_found_by_its_reference(
    db: Session, queue: FakeQueue, storage: MemoryStorage
) -> None:
    tender = notice(db, 3, HOME, buyer_reference="2026-10-CC")
    db.commit()
    begin(db, queue)
    robot = FakeRobot()
    drain(queue, robot)
    assert robot.calls == [
        ("find", ("www.marches-publics.gouv.fr", "2026-10-CC", "Nettoyage 3")),
        ("fetch", None),
    ]
    found = line(db, tender)
    assert found is not None and (found.status, found.origin, found.site) == (
        "done",
        "robot",
        "PLACE",
    )
    assert found.source_url == f"{HOME}/entreprise/consultation/4242?orgAcronyme=a1b"


def test_not_found_is_left_to_the_hand(db: Session, queue: FakeQueue) -> None:
    tender = notice(db, 3, HOME, buyer_reference="2026-10-CC")
    db.commit()
    begin(db, queue)
    robot = FakeRobot(found=RobotError("not_found"))
    drain(queue, robot)
    assert [name for name, _ in robot.calls] == ["find"]  # never a guess
    left = line(db, tender)
    assert left is not None and (left.status, left.outcome) == ("error", "not_found")
    assert left.message is not None and left.message.startswith("Consultation introuvable")


def test_found_but_too_big_opens_the_consultation(db: Session, queue: FakeQueue) -> None:
    """The page already found is the one to open by hand, not the search again."""
    notice(db, 3, HOME, buyer_reference="2026-10-CC")
    db.commit()
    begin(db, queue)
    drain(queue, FakeRobot(result=RobotError("too_big", "Ce DCE fait 738 Mo.")))
    db.expire_all()
    left = dce_library.library(db, "cleaning", 30, NOW, False, MemoryStorage()).manual
    assert [r.page_url for r in left] == [f"{HOME}/entreprise/consultation/4242?orgAcronyme=a1b"]
    assert left[0].message == "Ce DCE fait 738 Mo."


def test_the_references_of_older_notices_are_asked_once(db: Session, queue: FakeQueue) -> None:
    """Notices stored before Pilao kept the buyer's reference."""
    old: dict[str, Any] = {"buyer_reference": None}
    known = notice(db, 3, HOME, deadline_at=NOW + timedelta(days=4), **old)
    without = notice(db, 4, HOME, **old)
    missing = notice(db, 5, HOME, **old)
    notice(db, 6, HOME, cpv_codes=["45210000"], **old)  # BTP: off
    notice(db, 7, HOME, source="ted", source_id="7-2026", **old)
    notice(db, 8, HOME, deadline_at=NOW - timedelta(days=1), **old)
    twin = notice(db, 9, HOME, duplicate_of=notice(db, 10, HOME, source="ted").id, **old)
    db.commit()
    asked: list[list[str]] = []

    def references(ids: list[str]) -> dict[str, str | None]:
        asked.append(sorted(ids))
        return {"L-3": "2026-10-CC", "L-4": None, "L-9": "2026-TWIN"}

    begin(db, queue)
    robot = FakeRobot()
    while queue.pending_collects:
        queue.run_collect(robot, references)
    assert asked == [["L-3", "L-4", "L-5", "L-9"]]  # once per evening
    db.expire_all()
    assert (known.buyer_reference, without.buyer_reference) == ("2026-10-CC", "")
    assert (missing.buyer_reference, twin.buyer_reference) == ("", "2026-TWIN")
    assert [c[1][1] for c in robot.calls if c[0] == "find"] == ["2026-10-CC", "2026-TWIN"]


def test_boamp_in_trouble_does_not_stop_the_night(db: Session, queue: FakeQueue) -> None:
    """The chain is queued again before BOAMP is asked: even a job killed by its time limit
    leaves the night going."""
    older, ready = notice(db, 3, HOME, buyer_reference=None), notice(db, 4, PLACE)
    db.commit()
    robot = FakeRobot()

    def killed(ids: list[str]) -> dict[str, str | None]:
        raise TimeoutError("the job's time limit")

    def down(ids: list[str]) -> dict[str, str | None]:
        raise BoampUnavailable("down")

    chain = begin(db, queue)
    with pytest.raises(TimeoutError):
        queue.run_collect(robot, killed)
    assert robot.calls == [] and len(queue.pending_collects) == 1
    queue.run_collect(robot, down)  # asked once per evening: straight to the DCE
    taken = line(db, ready)
    assert taken is not None and taken.status == "done"
    drain(queue, robot)
    assert job(db, chain).status == "done"

    begin(db, queue)  # the next evening
    queue.run_collect(robot, down)
    db.expire_all()
    assert older.buyer_reference is None and len(queue.pending_collects) == 1
