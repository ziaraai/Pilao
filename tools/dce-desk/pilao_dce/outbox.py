"""What was taken and is not at Pilao yet. Each notice has its folder in « Pilao DCE », with a small
note (``_pilao.json``) that says where it stands: a closed program goes on at its next start."""

import asyncio
import json
import logging
from collections.abc import Callable
from dataclasses import dataclass, field, fields
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal, Self

from pilao_dce.files import folder_name, free_path
from pilao_dce.pieces import NEEDED, described, named
from pilao_dce.pilao import BadKey, Notice, Pilao, Refused

logger = logging.getLogger("pilao_dce")
NOTE = "_pilao.json"
OURS = "_"  # our own files begin with it, they are never sent

State = Literal["taking", "to_send", "draft", "given", "refused"]


@dataclass
class Parcel:
    """The files of one notice."""

    folder: Path
    id: str
    title: str
    state: State = "taking"
    complete: bool = False
    sent: list[str] = field(default_factory=list)
    problem: str | None = None
    buyer: str = ""
    site: str = ""
    at: str = ""  # when it was taken
    docs: list[str] = field(default_factory=list)  # what is in it, ZIPs opened
    holds: str = ""  # « 8 documents dans 1 ZIP : RC, CCTP »
    unseen: list[str] = field(default_factory=list)  # what the site names and that did not come

    @classmethod
    def load(cls, folder: Path) -> Self:
        note = json.loads((folder / NOTE).read_text("utf-8"))
        return cls(folder=folder, **note)

    @classmethod
    def open(cls, root: Path, notice: Notice) -> Self:
        """Its folder, the same one when the notice comes back."""
        for found in kept(cls, root):
            if found.id == notice.id:
                found.state, found.problem = "taking", None
                found.buyer, found.site = notice.buyer_name or "", notice.site
                found.save()
                return found
        name = folder_name(notice.deadline_at, notice.buyer_name, notice.title)
        folder = free_path(root, name)
        folder.mkdir(parents=True)
        parcel = cls(folder=folder, id=notice.id, title=notice.title)
        parcel.buyer, parcel.site = notice.buyer_name or "", notice.site
        parcel.save()
        return parcel

    def save(self) -> None:
        note = {f.name: getattr(self, f.name) for f in fields(self) if f.name != "folder"}
        path = self.folder / NOTE
        beside = path.with_suffix(".tmp")
        beside.write_text(json.dumps(note, ensure_ascii=False, indent=1), "utf-8")
        beside.replace(path)

    def files(self) -> list[Path]:
        return sorted(
            p
            for p in self.folder.iterdir()
            if p.is_file() and not p.name.startswith(OURS) and p.stat().st_size
        )

    def close(self, complete: bool) -> None:
        """Every file is there (or the person says so): it can go."""
        self.state, self.complete = "to_send", complete
        self.at = datetime.now(UTC).isoformat()
        self.save()


def kept[P: Parcel](kind: type[P], root: Path) -> list[P]:
    found = []
    for note in sorted(root.glob(f"*/{NOTE}")):
        try:
            found.append(kind.load(note.parent))
        except (OSError, ValueError, TypeError):
            logger.warning("unreadable note: %s", note)
    return found


class Outbox:
    def __init__(
        self, root: Path, pilao: Pilao, changed: Callable[[], None] = lambda: None
    ) -> None:
        self.root, self.pilao, self._changed = root, pilao, changed
        self.parcels: list[Parcel] = []
        self._more = asyncio.Event()

    def recover(self) -> None:
        """What was taken before, on this PC: what is not at Pilao yet leaves now."""
        self.parcels += [p for p in kept(Parcel, self.root) if p.state != "taking"]
        for old in self.parcels:
            if not old.at:  # taken by the first version of the program
                files = old.files()
                old.docs, old.holds = described(files)
                old.unseen = [p for p in NEEDED if p not in named(old.docs)]
                old.at = datetime.fromtimestamp(
                    (old.folder / NOTE).stat().st_mtime, UTC
                ).isoformat()
                old.save()
        self._more.set()

    def add(self, parcel: Parcel) -> None:
        self.parcels = [p for p in self.parcels if p.id != parcel.id] + [parcel]
        self._more.set()
        self._changed()

    @property
    def waiting(self) -> list[Parcel]:
        return [p for p in self.parcels if p.state == "to_send"]

    async def run(self, until_empty: bool = False) -> None:
        """One notice after the other. ``BadKey`` goes up: nothing leaves without a good key."""
        while True:
            while self.waiting:
                await self._send(self.waiting[0])
                self._changed()
            if until_empty:
                return
            self._more.clear()
            await self._more.wait()

    async def _send(self, parcel: Parcel) -> None:
        try:
            for path in parcel.files():
                if path.name not in parcel.sent:
                    await self.pilao.send(parcel.id, path)
                    parcel.sent.append(path.name)
                    parcel.save()
                    self._changed()
            there = await self.pilao.checked(parcel.id)
            if there.refused:
                parcel.state = "refused"
                parcel.problem = " ; ".join(f"{name} : {why}" for name, why in there.refused)
            elif parcel.complete:
                await self.pilao.finish(parcel.id)
                parcel.state = "given"
            else:
                parcel.state = "draft"
        except BadKey:
            raise
        except Refused as no:
            parcel.state, parcel.problem = "refused", no.message
        except OSError as gone:  # a file opened elsewhere, a folder moved
            parcel.state, parcel.problem = "refused", f"Fichier illisible : {gone.filename or gone}"
        parcel.save()
