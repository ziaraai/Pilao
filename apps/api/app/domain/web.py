"""A search on the Internet (ADR-088), without any AI: what is asked, the sites, the text.

The pages were written by anyone: only their address, their title and a short text go further,
and a link is only ever a public web page.
"""

import ipaddress
import re
from dataclasses import dataclass
from urllib.parse import urlsplit

SITES = 4  # under an answer: enough to check, few enough to be read
TEXT = 1500
TITLE = 120
QUESTION = 200

# an address may hold brackets: …/wiki/Saint-Étienne_(Loire)
_URL = r"\((?:[^()\s]|\([^()]*\))*\)"
_ONLY_LINKS = re.compile(rf"\s*\((?:\[[^\[\]]*\]{_URL}[\s,;]*)+\)")
# « [1](…) », « [annuaire.fr](…) »: where it comes from, not a word of the sentence
_NOTE = re.compile(rf"\s*\[(?:\d+|(?:[\w-]+\.)+[a-z]{{2,}})\]{_URL}")
_LINK = re.compile(rf"\[([^\[\]]*)\]{_URL}")
_BARE = re.compile(r"https?://[^\s<>\"]+")
_MARKS = re.compile(r"\*\*|__|`|^[ \t]*(?:#{1,6}|[-*•])[ \t]+", re.MULTILINE)
_REFERENCE = re.compile(r"\br-[0-9a-f]{8}\b")


@dataclass(frozen=True)
class Site:
    url: str
    title: str
    host: str  # « embassy-finder.com »


def _cut(text: str, limit: int) -> str:
    if len(text) <= limit:
        return text
    return text[: limit - 1].rsplit(" ", 1)[0].rstrip() + "…"


def tidy(question: str) -> str:
    """What is searched: a line, without Pilao's own references nor a tag of the prompt."""
    return " ".join(_REFERENCE.sub(" ", question).replace("<", "‹").split())[:QUESTION]


def _host(url: str) -> str | None:
    """The site of a public page; None for anything else, which is never made a link."""
    try:
        parts = urlsplit(url)
        host = (parts.hostname or "").rstrip(".")
    except ValueError:
        return None
    if parts.scheme not in ("http", "https") or parts.username is not None or "." not in host:
        return None
    try:
        ipaddress.ip_address(host)
    except ValueError:
        return host.removeprefix("www.")
    return None


def sites(text: str, annotations: object) -> list[Site]:
    """The pages the answer comes from: those its text names first, one of each site."""
    found: dict[str, Site] = {}
    for note in annotations if isinstance(annotations, list) else []:
        kind = note.get("type") if isinstance(note, dict) else None
        page = note.get(kind) if kind in ("url_citation", "web_search_citation") else None
        url = page.get("url") if isinstance(page, dict) else None
        if not isinstance(page, dict) or not isinstance(url, str) or url in found:
            continue
        host = _host(url)
        if host is None:
            continue
        title = " ".join(str(page.get("title") or "").split()) or host
        found[url] = Site(url, _cut(title, TITLE), host)
    first: dict[str, Site] = {}
    for site in sorted(found.values(), key=lambda s: s.url not in text):
        first.setdefault(site.host, site)
    return list(first.values())[:SITES]


def _named(link: re.Match[str]) -> str:
    url = link.group().rstrip(".,;:!?)")
    return (_host(url) or "") + link.group()[len(url) :]


def plain(text: str) -> str:
    """The answer as it is said: the links are shown apart."""
    text = _NOTE.sub("", _ONLY_LINKS.sub("", text))
    text = _BARE.sub(_named, _LINK.sub(r"\1", text))
    lines = (" ".join(line.split()) for line in _MARKS.sub("", text).splitlines())
    return _cut("\n".join(line for line in lines if line), TEXT)
