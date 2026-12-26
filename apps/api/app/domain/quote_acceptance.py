"""A quote answered by its client from a link (ADR-093): what the link still allows, what makes
a signature, where the link goes in the e-mail. Pure rules."""

import re
from collections.abc import Sequence
from datetime import date
from itertools import pairwise
from math import hypot
from typing import Literal

LinkState = Literal["open", "expired", "changed", "accepted", "refused"]
Point = tuple[float, float]

FRAME = 2.0  # the frame to sign in: twice as wide as high, on the screen as on the PDF
MAX_STROKES, MAX_POINTS = 80, 6000
SHORTEST = 0.12  # of the frame's width, all strokes together: less is a slip of the finger
NOT_SIGNED = "Signez dans le cadre avec votre doigt ou la souris."

MARK = "[lien du devis]"
_MARK = re.compile(r"\[\s*lien\s+du\s+devis\s*\]", re.IGNORECASE)


def link_state(
    *,
    answer: str | None,
    same_version: bool,
    stage: str,
    until: date | None,
    today: date,
) -> LinkState:
    """``same_version``: the quote still has the very files the link was made for. A quote the
    company marked accepted by itself can still be signed."""
    if answer == "accepted":
        return "accepted"
    if answer == "refused":
        return "refused"
    if not same_version or stage not in ("sent", "accepted"):
        return "changed"
    if until is not None and until < today:
        return "expired"
    return "open"


def signature_problem(strokes: Sequence[Sequence[Point]]) -> str | None:
    drawn = sum(
        hypot(b[0] - a[0], (b[1] - a[1]) / FRAME) for stroke in strokes for a, b in pairwise(stroke)
    )
    return NOT_SIGNED if drawn < SHORTEST else None


_SYSTEMS = (
    ("iPhone", "iPhone"),
    ("iPad", "iPad"),
    ("Android", "Android"),
    ("Windows", "Windows"),
    ("Mac OS X", "Mac"),
    ("Linux", "Linux"),
)
_BROWSERS = (  # the most particular first: most of them say « Safari » as well
    ("SamsungBrowser", "Samsung Internet"),
    ("Edg", "Edge"),
    ("FxiOS", "Firefox"),
    ("Firefox", "Firefox"),
    ("CriOS", "Chrome"),
    ("Chrome", "Chrome"),
    ("Safari", "Safari"),
)


def device_of(browser: str | None) -> str | None:
    """« Safari, iPhone », from what the browser says of itself."""
    said = [
        next((name for mark, name in names if mark in (browser or "")), None)
        for names in (_BROWSERS, _SYSTEMS)
    ]
    return ", ".join(s for s in said if s) or None


def with_link(message: str, url: str) -> str | None:
    """The message with the address in place of its mark; None when the mark was taken off."""
    text, found = _MARK.subn(lambda _: url, message)
    return text if found else None
