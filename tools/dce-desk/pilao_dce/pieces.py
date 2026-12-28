"""What was taken, in the words of a DCE. By the names alone, ZIPs opened: Pilao reads the files
themselves later, this only tells the person at once that something is not there."""

import contextlib
import re
import unicodedata
import zipfile
import zlib
from collections.abc import Iterable
from pathlib import Path
from typing import IO

NEEDED = ("RC", "CCTP")  # without them, the person looks before the DCE is said complete
_RULES = (
    ("RC", r"\brc\d*\b|(reglement|lettre) (de )?(la )?consultation"),
    ("CCAP", r"ccap|clauses administratives particulieres"),
    ("CCTP", r"cctp|\bccp\b|clauses (techniques )?particulieres|cahier des charges"),
    ("AE", r"\bae\b|acte (d )?engagement|\battri ?1\b"),
    ("prix", r"\b(bpu|bpm|dpgf|dqe)\b|bordereau (des )?prix|decomposition (du )?prix|quantitatif"),
)


def _plain(name: str) -> str:
    text = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", " ", text).strip()


def _piece(name: str) -> str | None:
    plain = _plain(re.split(r"[/\\]", name)[-1])
    if plain.startswith("annexe"):  # « Annexe 2 au CCTP - liste des locaux »
        return None
    return next((piece for piece, rule in _RULES if re.search(rule, plain)), None)


def named(names: Iterable[str]) -> list[str]:
    """The pieces these files are, each once, in the order of a DCE."""
    there = {_piece(name) for name in names}
    return [piece for piece, _ in _RULES if piece in there]


def _names(file: Path | IO[bytes], deep: bool) -> list[str]:
    found: list[str] = []
    with zipfile.ZipFile(file) as z:
        for name in z.namelist():
            found.append(name)
            if deep and name.lower().endswith(".zip"):
                with contextlib.suppress(Exception), z.open(name) as one:
                    found += _names(one, deep=False)
    return found


def inside(path: Path) -> list[str]:
    """Its own name, or those of the files it holds."""
    if path.suffix.lower() == ".zip":
        with contextlib.suppress(zipfile.BadZipFile, OSError, ValueError):
            return _names(path, deep=True)
    return [path.name]


def whole(path: Path) -> bool:
    """False: a ZIP (or a Word, an Excel) cut or damaged on its way."""
    with path.open("rb") as f:
        if f.read(2) != b"PK":
            return True
    try:
        with zipfile.ZipFile(path) as z:
            return z.testzip() is None
    except (zipfile.BadZipFile, EOFError, OSError, zlib.error):
        return False
    except (RuntimeError, NotImplementedError):  # a password, a rare compression: we cannot say
        return True
