"""The look of the memoir (ADR-108): four of our own, the cover, the contents and the table of
the requirements each left out at will. The compact one is proposed when the RC counts pages."""

import math
from collections.abc import Mapping
from dataclasses import asdict, dataclass
from typing import Any, Literal, get_args

from app.domain.memoir_plan import BODY_SIZE, WORDS_PER_PAGE

Template = Literal["bandeau", "moderne", "sobre", "compact"]
TEMPLATES: tuple[Template, ...] = get_args(Template)
LABELS: dict[Template, str] = {
    "bandeau": "Bandeau",
    "moderne": "Moderne",
    "sobre": "Sobre",
    "compact": "Compact",
}
BODY: dict[Template, float] = {"bandeau": 10.5, "moderne": 10.5, "sobre": 10.5, "compact": 10}
# What its narrower margins and closer lines hold on a page, for the same size of letters.
DENSITY: dict[Template, float] = {"bandeau": 1, "moderne": 1, "sobre": 1, "compact": 1.18}


@dataclass(frozen=True)
class Layout:
    template: Template = "bandeau"
    cover: bool = True
    contents: bool = True
    requirements: bool = True

    def stored(self) -> dict[str, Any]:
        return asdict(self)


def _read(stored: Mapping[str, Any] | None) -> Layout | None:
    if not stored or stored.get("template") not in TEMPLATES:
        return None
    parts = {k: bool(stored.get(k, True)) for k in ("cover", "contents", "requirements")}
    return Layout(stored["template"], **parts)


def layout_for(own: Mapping[str, Any] | None, max_pages: int | None) -> Layout:
    """What the company chose; else the compact one when the pages are counted."""
    return _read(own) or Layout("compact" if max_pages else "bandeau")


def pages(
    words: int, template: Template, font_size: float | None = None, chapters: int = 1
) -> int | None:
    """About how many pages these words fill, in this look and in the font the RC imposes; the
    cover and the contents apart."""
    if not words:
        return None
    size = font_size or BODY[template]
    text = words / (WORDS_PER_PAGE * DENSITY[template] * (BODY_SIZE / size) ** 2)
    # a chapter opens a page: the one before it is left half empty
    return math.ceil(text + (0 if template == "compact" else 0.4 * (chapters - 1)))
