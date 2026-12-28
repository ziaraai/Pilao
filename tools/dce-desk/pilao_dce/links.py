"""Among what can be clicked on a page, the files of the DCE.

Written without having seen what each site shows after its captcha: general rules, and the person
is there when nothing is recognised. What signs in, deposits, asks or pays is never clicked.
"""

import re
from collections.abc import Sequence
from dataclasses import dataclass
from urllib.parse import urljoin, urlsplit

_EXTENSION = (
    r"\.(?:pdf|docx?|docm|odt|rtf|xlsx?|xlsm|ods|csv|txt|pptx?|zip|7z|rar|dwg|dxf|ifc|jpe?g|png"
    r"|tiff?|xml|p7s)\b"
)
_FILE = re.compile(_EXTENSION, re.IGNORECASE)
_NOWHERE = re.compile(r"\s*(#.*|javascript:\s*(void\b.*)?;?\s*)?$", re.IGNORECASE)
_DOWNLOAD = re.compile(r"t[ée]l[ée]charg|download|getfile|recup(?:erer)?fichier", re.IGNORECASE)
_WHOLE = re.compile(
    r"(?=.*(?:t[ée]l[ée]charg|r[ée]cup[ée]r|\.zip|\bzip\b))"
    r".*\b(?:tout|tous|toutes|int[ée]gralit[ée]|l.ensemble|dossier complet|dce complet)\b",
    re.IGNORECASE | re.DOTALL,
)
_PIECE = re.compile(
    r"^\W*(?:(?:le |la |l.)?(?:dce|rc|cctp|ccap|ccp|ccag|bpu|dpgf|dqe)\b"
    r"|r[èe]glement de (?:la )?consultation|acte d.engagement|pi[èe]ces? \w+|annexes?\b"
    r"|dossier de consultation|bordereau|cadre de r[ée]ponse|cahier des)",
    re.IGNORECASE,
)
# never, whatever the link leads to
_HELP = re.compile(
    r"guide (?:d.utilisation|utilisateur|de l.utilisateur)|manuel (?:d.utilisation|utilisateur)"
    r"|documentation|conditions g[ée]n[ée]rales|\bcgu\b|mentions l[ée]gales|pr[ée]-?requis"
    r"|\b(?:adobe|acrobat|winzip|java)\b",
    re.IGNORECASE,
)
# never, unless it is the very name of a file (« Questions-réponses.pdf »)
_OTHER = re.compile(
    r"identifi|connexion|connecte|\blog.?in\b|inscri|mot de passe|\bcompte\b|d[ée]p[oôo]|d[ée]pos"
    r"|\bplis?\b|question|correspondance|pa[iy]e|panier|\bdume\b|\baide\b|accueil|retour|imprimer"
    r"|rafra[iî]chir|partager|alerte|abonne|anonyme|deconnexion|d[ée]connexion",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class Element:
    """What ``scan.js`` says of one link or button that can be seen."""

    n: int  # its mark on the page
    tag: str
    text: str
    href: str = ""
    title: str = ""
    onclick: str = ""
    download: bool = False
    row: str = ""  # the rest of its line: « CCTP lot 1 » beside « Télécharger »

    @property
    def label(self) -> str:
        own = self.text or self.title
        if self.row and not _is_file_name(own) and not _PIECE.search(own):
            own = self.row
        return " ".join((own or self.href.rsplit("/", 1)[-1]).split())[:120]


def _same_site(href: str, page: str) -> bool:
    """The page's own domain: « dl.example.fr » for « www.example.fr »."""
    there, here = (urlsplit(u).hostname or "" for u in (href, page))
    return there.split(".")[-2:] == here.split(".")[-2:]


def _is_file_name(text: str) -> bool:
    return _FILE.search(text) is not None


def _allowed(e: Element, page: str) -> bool:
    said = f"{e.text} {e.title}"
    if _HELP.search(said) or (_OTHER.search(said) and not _is_file_name(said)):
        return False
    target = urljoin(page, e.href)
    scheme = urlsplit(target).scheme
    if e.href and scheme not in ("http", "https", "javascript"):
        return False
    return scheme == "javascript" or not e.href or _same_site(target, page)


def _is_file(e: Element) -> bool:
    if e.download or _is_file_name(f"{e.text} {e.title}"):
        return True
    path = urlsplit(e.href).path
    return bool(_is_file_name(path) or _DOWNLOAD.search(f"{e.text} {e.title} {e.href} {e.onclick}"))


def _once(elements: Sequence[Element], page: str) -> list[Element]:
    """A row often gives the same file twice: its name, and « Télécharger ». Where the address
    leads nowhere, only the script tells two files apart."""
    seen = {("", "")}
    kept = []
    for e in elements:
        key = ("" if _NOWHERE.match(e.href) else urljoin(page, e.href), e.onclick)
        if key != ("", "") and key in seen:
            continue
        seen.add(key)
        kept.append(e)
    return kept


def choose(elements: Sequence[Element], page: str) -> list[Element]:
    """The files to take, in the page's order: the ZIP of everything when there is one."""
    possible = [e for e in elements if _allowed(e, page)]
    files = [e for e in possible if _is_file(e)]
    whole = [e for e in files if _WHOLE.search(f"{e.text} {e.title}")]
    if whole:
        return whole[:1]
    return _once(files or [e for e in possible if _PIECE.search(e.text)], page)


def separate(elements: Sequence[Element], page: str) -> list[Element]:
    """The files one by one, when the ZIP of everything did not come."""
    whole = {e.n for e in choose(elements, page)}
    return choose([e for e in elements if e.n not in whole], page)


def file_name(text: str) -> str | None:
    """« RC.pdf » of « RC.pdf (1.2 Mo) »; None when the text names no file."""
    found = _FILE.search(text)
    return text[: found.end()].strip() if found else None


def listed(names: Sequence[str]) -> list[str]:
    """The files a page names, less what the site gives for its own use."""
    return [name for name in names if not _HELP.search(name)]
