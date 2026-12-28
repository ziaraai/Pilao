"""What was taken and is not at Pilao yet. Each notice has its folder in « Pilao DCE », with a small
note (``_pilao.json``) that says where it stands: a closed program goes on at its next start."""

import asyncio
import json
import logging
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal, Self

from pilao_dce.files import folder_name, free_path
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
    holds: str = ""  # « 3 fichiers : RC, CCTP »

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
                found.save()
                return found
        name = folder_name(notice.deadline_at, notice.buyer_name, notice.title)
        folder = free_path(root, name)
        folder.mkdir(parents=True)
        parcel = cls(folder=folder, id=notice.id, title=notice.title)
        parcel.save()
        return parcel

    def save(self) -> None:
        note = {
            "id": self.id,
            "title": self.title,
            "state": self.state,
            "complete": self.complete,
            "sent": self.sent,
            "problem": self.problem,
            "holds": self.holds,
        }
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
        """What an earlier run did not finish sending."""
        self.parcels += [p for p in kept(Parcel, self.root) if p.state == "to_send"]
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
