"""What was taken, in the words of a DCE. By the names alone, ZIPs opened: Pilao reads the files
themselves later, this only tells the person at once that something is not there."""

import contextlib
import re
import unicodedata
import zipfile
import zlib
from collections.abc import Iterable
from difflib import SequenceMatcher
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
        for entry in z.infolist():
            if entry.is_dir():
                continue
            if deep and entry.filename.lower().endswith(".zip"):
                with contextlib.suppress(Exception), z.open(entry) as one:
                    found += _names(one, deep=False)
                    continue
            found.append(_read(entry))
    return found


def _read(entry: zipfile.ZipInfo) -> str:
    """Some ZIPs hold names in UTF-8 and do not say so: « RÃ¨glement »."""
    if not entry.flag_bits & 0x800:
        with contextlib.suppress(UnicodeError):
            return entry.filename.encode("cp437").decode("utf-8")
    return entry.filename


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


def described(files: list[Path], labels: Iterable[str] = ()) -> tuple[list[str], str]:
    """Every document taken, ZIPs opened, and « 8 documents dans 1 ZIP : RC, CCTP »."""
    docs = [name for path in files for name in inside(path)]
    text = "1 document" if len(docs) == 1 else f"{len(docs)} documents"
    if len(files) == 1 and files[0].suffix.lower() == ".zip":
        text += " dans 1 ZIP"
    there = named([*docs, *labels])
    return docs, f"{text} : {', '.join(there)}" if there else text


def _stem(name: str) -> str:
    base = re.split(r"[/\\]", name)[-1]
    return _plain(base.rpartition(".")[0] or base)


def _alike(a: str, b: str) -> bool:
    """The same file under two names: « 2. Annexe 1 » and « 26-12 Annexe 1 »."""
    if f" {a} " in f" {b} " or (len(b) > 4 and f" {b} " in f" {a} "):
        return True
    same_numbers = re.findall(r"\d+", a) == re.findall(r"\d+", b)
    return same_numbers and SequenceMatcher(None, a, b).ratio() > 0.85


def absent(listed: Iterable[str], held: Iterable[str]) -> list[str]:
    """What the site lists and that is not among what came."""
    there = {_stem(name) for name in held}
    out = []
    for name in dict.fromkeys(listed):
        wanted = re.sub(r"^\d+ (?=\D)", "", _stem(name))
        if wanted and not any(_alike(wanted, one) for one in there):
            out.append(name)
    return out
