"""The files taken: a folder and a name Windows accepts, what the file really is."""

import re
import zipfile
from datetime import datetime
from pathlib import Path

MAX_NAME, MAX_FOLDER = 120, 110
_FORBIDDEN = re.compile(r'[<>:"/\\|?*\x00-\x1f]+')
_RESERVED = re.compile(r"^(con|prn|aux|nul|com\d|lpt\d)$", re.IGNORECASE)
KNOWN = frozenset(
    (
        ".pdf",
        ".doc",
        ".docx",
        ".docm",
        ".odt",
        ".rtf",
        ".xls",
        ".xlsx",
        ".xlsm",
        ".ods",
        ".csv",
        ".txt",
        ".ppt",
        ".pptx",
        ".odp",
        ".zip",
        ".7z",
        ".rar",
        ".dwg",
        ".dxf",
        ".dwf",
        ".ifc",
        ".rvt",
        ".jpg",
        ".jpeg",
        ".png",
        ".tif",
        ".tiff",
        ".gif",
        ".xml",
        ".json",
        ".html",
        ".htm",
        ".eml",
        ".msg",
        ".p7s",
        ".kml",
        ".shp",
        ".gpx",
        ".mpp",
    )
)
_BY_START = (
    (b"%PDF", ".pdf"),
    (b"{\\rtf", ".rtf"),
    (b"7z\xbc\xaf\x27\x1c", ".7z"),
    (b"Rar!", ".rar"),
    (b"AC10", ".dwg"),
    (b"\xff\xd8\xff", ".jpg"),
    (b"\x89PNG", ".png"),
)


def _clean(text: str) -> str:
    return " ".join(_FORBIDDEN.sub(" ", text).split())


def folder_name(deadline_at: str | None, buyer: str | None, title: str) -> str:
    """« 2027-01-22 SDIS de l'Allier - Nettoyage des locaux »: sorted by deadline in Windows."""
    day = "Sans date"
    if deadline_at:
        day = datetime.fromisoformat(deadline_at).date().isoformat()
    who = _clean(buyer or "")[:50].strip()
    what = _clean(title)
    name = f"{day} {who} - {what}" if who else f"{day} - {what}"
    return name[:MAX_FOLDER].rstrip(" .-")


def safe_name(name: str) -> str:
    """The name a site gives, without any folder: it can only land where we put it."""
    base = _clean(re.split(r"[/\\]", re.sub(r"^[A-Za-z]:(?=[/\\])", "", name))[-1]).strip(" .")
    if not base:
        return "fichier"
    stem, dot, ext = base.rpartition(".")
    if not dot or len(ext) > 6:
        stem, dot, ext = base, "", ""
    if _RESERVED.match(stem):
        stem = f"_{stem}"
    return f"{stem[: MAX_NAME - len(ext) - 1].rstrip()}{dot}{ext}"


def _start(path: Path, size: int = 1024) -> bytes:
    with path.open("rb") as f:
        return f.read(size)


def _kind(path: Path) -> str | None:
    start = _start(path)
    for mark, extension in _BY_START:
        if start.startswith(mark):
            return extension
    if start.startswith(b"PK"):
        try:
            with zipfile.ZipFile(path) as z:
                inside = z.namelist()
        except (zipfile.BadZipFile, OSError, ValueError):
            return ".zip"
        for folder, extension in (("word/", ".docx"), ("xl/", ".xlsx"), ("ppt/", ".pptx")):
            if any(n.startswith(folder) for n in inside):
                return extension
        return ".zip"
    return None


def real_name(name: str, path: Path) -> str:
    """AWS gives some PDF as « unknown », others as « index.cfm »: the extension comes from the
    file itself. A name that already has one of a document is left as it is."""
    extension = Path(name).suffix.lower()
    if extension in KNOWN:
        return name
    kind = _kind(path)
    if kind is None:
        return name
    is_script = re.fullmatch(r"\.(cfm|cfc|php|aspx?|jsp|do|action|bin|download)", extension)
    return (name[: -len(extension)] if is_script else name) + kind


def is_web_page(name: str, path: Path) -> bool:
    """The site answered with a page (session over, error) in place of the file."""
    if Path(name).suffix.lower() in (".html", ".htm", ".xml"):
        return False
    start = _start(path).lstrip(b"\xef\xbb\xbf \t\r\n").lower()
    return start.startswith((b"<!doctype html", b"<html"))


def free_path(folder: Path, name: str) -> Path:
    path, n = folder / name, 2
    while path.exists():
        path = folder / f"{Path(name).stem} ({n}){Path(name).suffix}"
        n += 1
    return path


_NAMELESS = re.compile(
    r"^(unknown|index|download|t[ée]l[ée]charg\w*|fichiers?|file|getfile|document|sans.?nom)?\W*\d*$",
    re.IGNORECASE,
)


def told_name(given: str, label: str) -> str:
    """The name of the site's page when the file comes as « unknown »."""
    if not label or not _NAMELESS.match(Path(given).stem):
        return given
    return safe_name(
        re.sub(r"\W*\d+([.,]\d+)?\s*([kmg]?o|[kmg]b|octets)\b.*$", "", label, flags=re.I)
    )
