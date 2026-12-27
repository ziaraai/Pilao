"""An « acte d'engagement » read as pieces for the rules (ADR-098), whatever its file.

What a blank, a box and a table of labels look like is the same in a Word file and in a PDF: this
module knows it. The way to get at the words and to write in their place is the one of each file:
:mod:`app.exports.commitment_docx`, :mod:`app.exports.commitment_pdf`.
"""

import re
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass, replace
from itertools import pairwise
from typing import Protocol

from app.domain.commitment import Piece, fields_of, words

BOX = "\ue000"  # stands for a box in the text of a paragraph
LINE = "\ue001"  # stands for a tab, or a line, that draws the place to write
BOX_CHARS = "☐□❏❑❒◻▢"
# Dots, a line, a tab that draws them; not the full stop of « M. » just before
LEADER = re.compile(
    r"\ue001|(?!(?<=\w)\.[ \u00a0])(?:[.…_‥][ \u00a0]?){3,}[.…_‥]|(?:…[ \u00a0]?)+…"
    r"|(?<=[:\s])…(?=\s*$)"
)
_BRACKETS = r"\[[ \u00a0.]{0,4}\]"  # « [ ] accepte »
_TOKEN = re.compile(f"[{BOX}{BOX_CHARS}]|{_BRACKETS}|{LEADER.pattern}")
UNIT = re.compile(
    r"^[\s\u00a0]*(?:€|%|euros?)?(?:[\s\u00a0]*(?:h\.?t\.?|t\.?t\.?c\.?))?\s*$",
    re.IGNORECASE,
)
_SUMMARY = re.compile(r"(?:[\t\ue001]|[.…]{3,}\s*)\d{1,3}\s*$")
_TELLS = re.compile(r"\s*\[\s*indiquer\b", re.IGNORECASE)  # « [Indiquer le nom commercial… ] »
_YES_NO = re.compile(r"\W*oui\W+(?:ou\W+)?non\W*", re.IGNORECASE)
LETTERS = re.compile(r"[^\W\d_]")


class NothingToFill(Exception):
    """No blank of the company was recognised: the act is filled by hand."""


class Spot:
    """A place of the document: a blank to fill, or a box to tick."""

    def write(self, value: str, todo: bool) -> None:
        raise NotImplementedError

    def tick(self) -> None:
        raise NotImplementedError


class Paragraph(Protocol):
    """A paragraph of the file: its text, and the places in it."""

    text: str

    def dots(self, start: int, end: int) -> Spot: ...

    def box(self, start: int, end: int) -> Spot: ...

    def after(self) -> Spot: ...

    def inside(self) -> Spot: ...


class CellPlace(Protocol):
    """A cell of a table."""

    def paragraphs(self) -> Sequence[Paragraph]: ...

    def spot(self) -> Spot: ...


@dataclass
class CellRead:
    place: CellPlace
    column: int
    text: str  # its words, boxes left out
    empty: bool  # nothing, dots or a unit: a place to write
    box: bool  # a box and nothing else
    picture: bool = False  # that box is a picture: maybe only an icon

    @property
    def said(self) -> bool:
        return bool(LETTERS.search(self.text)) and not self.empty


class Grid(Spot):
    """One cell for each character (« N° SIRET | | | | … »)."""

    def __init__(self, cells: Sequence[Spot]) -> None:
        self.cells = cells

    def write(self, value: str, todo: bool) -> None:
        said = re.sub(r"\s", "", value)
        if len(said) == len(self.cells):
            for cell, char in zip(self.cells, said, strict=True):
                cell.write(char, todo)
        else:
            self.cells[0].write(value, todo)


class PieceReader:
    """The act as pieces for the rules, and the places they number. A file says its paragraphs
    and its tables, in order, with ``_paragraphs`` and ``_table``."""

    def __init__(self) -> None:
        self.pieces: list[Piece] = []
        self.spots: list[Spot] = []
        self.tables = 0
        self.in_row = False  # inside a row of several cells

    def _more(self, paragraph: Paragraph) -> None:
        """What a paragraph holds besides its text."""

    def _nested(self, cell: CellPlace) -> bool:
        """Read the table a cell holds, if any."""
        return False

    def to_bytes(self) -> bytes:
        raise NotImplementedError

    # one piece at a time

    def _spot(self, spot: Spot) -> int:
        self.spots.append(spot)
        return len(self.spots) - 1

    def _passage(self, text: str) -> None:
        if LETTERS.search(text):
            self.pieces.append(Piece(" ".join(text.split()), cell=self.in_row))

    def _blank(self, spot: Spot, label: str, **more: object) -> None:
        self.pieces.append(
            Piece(" ".join(label.split()), blank=self._spot(spot), **more)  # type: ignore[arg-type]
        )

    def _paragraphs(self, read: Sequence[Paragraph], cell: bool = False) -> None:
        shown = [i for i, p in enumerate(read) if p.text.strip()]
        stacked = cell and _stacked([read[i].text for i in shown])
        for order, i in enumerate(shown):
            paragraph = read[i]
            following = read[shown[order + 1]].text if order + 1 < len(shown) else ""
            if _TELLS.match(paragraph.text) and i + 1 < len(read) and i + 1 not in shown:
                self._blank(read[i + 1].inside(), paragraph.text)
            else:
                self._paragraph(paragraph, following, stacked)
            self._more(paragraph)

    def _paragraph(self, paragraph: Paragraph, following: str, stacked: bool) -> None:
        if _SUMMARY.search(paragraph.text) and not paragraph.text.lstrip().startswith("."):
            return  # a line of the table of contents
        start = 0
        for line in paragraph.text.split("\n"):
            self._line(paragraph, start, line, following if "\n" not in paragraph.text else "")
            start += len(line) + 1
        text = paragraph.text.strip()
        if stacked and not _TOKEN.search(text):
            self.pieces.pop()
            self._blank(paragraph.after(), text)

    def _line(self, paragraph: Paragraph, offset: int, line: str, following: str) -> None:
        tokens = list(_TOKEN.finditer(line))
        if not tokens:
            self._passage(line)
            label = line.strip()
            if label.endswith(":") and "\n" not in paragraph.text and not _only_dots(following):
                self._blank(paragraph.after(), label, weak=True)
            return
        first = line[: tokens[0].start()]
        if _is_box(tokens[0][0]):
            self._passage(first)
        for i, token in enumerate(tokens):
            until = tokens[i + 1].start() if i + 1 < len(tokens) else len(line)
            after = line[token.end() : until]
            if _is_box(token[0]):
                spot = paragraph.box(offset + token.start(), offset + token.end())
                self.pieces.append(Piece(" ".join(after.split()), box=self._spot(spot)))
                if token is tokens[-1] and after.rstrip().endswith(":"):
                    self._blank(paragraph.after(), after, weak=True)
                continue
            before = line[tokens[i - 1].end() if i else 0 : token.start()]
            if not LETTERS.search(before) and i == 0:
                last = self.pieces[-1] if self.pieces else Piece()
                if last.blank is not None:  # the dots go on, on a second line
                    continue
                before = last.text
            spot = paragraph.dots(offset + token.start(), offset + token.end())
            self._blank(spot, before, right=after.strip())

    # tables

    def _table(self, rows: Sequence[list[CellRead]]) -> None:
        self.tables += 1
        number = self.tables
        titles: dict[int, str] = {}  # the row of titles above, by column
        above_filled = False
        ticked = {c.column for row in rows for c in row if c.box}  # the columns of real boxes
        for index, row in enumerate(rows):
            if not row:
                continue
            blanks = [c for c in row if c.empty]
            if not any(c.said or c.box for c in row):
                if above_filled:  # an empty line under a row of titles
                    for cell in blanks:
                        if title := titles.get(cell.column):
                            self._blank(cell.place.spot(), title, table=number, row=index)
                above_filled = False
                continue
            self.in_row = len(row) > 1
            self._row(row, (number, index, titles), ticked)
            self.in_row = False
            titled = [c for c in row if c is not row[0] or not c.empty]  # an empty corner is fine
            above_filled = len(titled) > 1 and all(c.said for c in titled)
            if above_filled:
                titles = {c.column: c.text for c in row}

    def _row(
        self, row: list[CellRead], where: tuple[int, int, dict[int, str]], ticked: set[int]
    ) -> None:
        label: CellRead | None = None
        chosen = False  # the words that follow a box are a choice, not a label
        i = 0
        while i < len(row):
            cell = row[i]
            if cell.picture and len([c for c in row if c.said]) != 1:
                pass  # an icon beside « Mode de passation | Procédure adaptée »
            elif cell.box:
                paragraph = next(p for p in cell.place.paragraphs() if _find_box(p) >= 0)
                at = _find_box(paragraph)
                spot = paragraph.box(at, at + 1)
                self.pieces.append(Piece(_words_after(row, i), box=self._spot(spot)))
                label, chosen = None, True
            elif cell.empty:
                before = len(self.pieces)
                i = self._empty(row, i, None if chosen else label, where, ticked)
                chosen = any(p.box is not None for p in self.pieces[before:])
                continue
            else:
                self._inside(cell, i + 1 < len(row) and row[i + 1].empty and not chosen)
                if label is not None and _YES_NO.fullmatch(cell.text):  # « PME : | OUI - NON | »
                    cell = replace(cell, text=f"{label.text} {cell.text}")
                label = cell
            i += 1

    def _empty(
        self,
        row: list[CellRead],
        i: int,
        label: CellRead | None,
        where: tuple[int, int, dict[int, str]],
        ticked: set[int],
    ) -> int:
        """An empty cell (or a run of them) after ``label``; gives back the next index."""
        table, index, titles = where
        end = i
        while end < len(row) and row[end].empty:
            end += 1
        cells = row[i:end]
        if label is None or not _asks(label.text):
            # an empty cell before « Signant pour le compte de la société »: a box, maybe
            choices = not any(c.box for c in row) and all(
                after.said or after.empty for c, after in pairwise(row) if c.empty
            )
            if choices and not row[-1].empty and cells[-1].column not in ticked:
                spot = self._spot(cells[-1].place.spot())
                self.pieces.append(Piece(row[end].text, box=spot, weak=True))
            return end
        if len(cells) >= 9:
            grid = Grid([c.place.spot() for c in cells])
            self._blank(grid, label.text, table=table, row=index)
            return end
        titled = len(cells) > 1 and any(titles.get(c.column) for c in cells)
        where_ = {"table": table, "row": index}
        units = [LEADER.sub("", c.text).strip() for c in cells]
        if any(units) and not titled:  # « MONTANT | | € HT », « TVA | ……% | | € »
            asked = 2 if "%" in units[0] and len(cells) > 1 and not units[1] else 1
            for n in range(asked):
                unit = units[n] or next((u for u in units[n + 1 :] if u), "")
                self._blank(cells[n].place.spot(), label.text, right=unit, **where_)
            return end
        for c in cells if titled else cells[:1]:
            column = titles.get(c.column, "")
            self._blank(c.place.spot(), label.text, column=column, **where_)
        return end

    def _inside(self, cell: CellRead, next_empty: bool) -> None:
        if self._nested(cell.place):
            return
        paragraphs = cell.place.paragraphs()
        if next_empty and not any(_TOKEN.search(p.text) for p in paragraphs):
            return  # the label of the empty cell, which says it
        self._paragraphs(paragraphs, cell=True)


def _find_box(paragraph: Paragraph) -> int:
    return next((i for i, c in enumerate(paragraph.text) if c == BOX or c in BOX_CHARS), -1)


def _is_box(token: str) -> bool:
    return token[0] in BOX + BOX_CHARS + "["


def _words_after(row: Sequence[CellRead], i: int) -> str:
    """The words of the row after a box, up to the next box or the next empty cell."""
    said: list[str] = []
    for cell in row[i + 1 :]:
        if cell.said:
            said.append(cell.text)
        elif said or cell.box:
            break
    return " ".join(said)


def _only_dots(text: str) -> bool:
    return bool(LEADER.search(text)) and not LETTERS.search(text)


def _asks(text: str) -> bool:
    """A cell that asks something: « Le candidat | ☐ | Accepte » only introduces two boxes."""
    return bool(words(text)) and words(text) not in ("le candidat", "ou", "et", "x")


def _stacked(texts: Sequence[str]) -> bool:
    """« Nom commercial… / Adresse… / Téléphone / Numéro SIRET » in one cell: each line is a label
    followed by nothing."""
    bare = [t.strip() for t in texts if not t.strip().endswith(":")]
    return len([t for t in bare if len(t) < 120 and fields_of(t) not in ((), ("sign",))]) >= 3


def fill_act(
    reader: PieceReader, texts: Mapping[int, tuple[str, bool]], ticks: Collection[int]
) -> bytes:
    """Writes ``texts`` (the words and whether they are to complete) and ticks ``ticks``, the last
    places first: what is written in a paragraph never moves the places before it."""
    for number in sorted({*texts, *ticks}, reverse=True):
        if number in texts:
            reader.spots[number].write(*texts[number])
        else:
            reader.spots[number].tick()
    return reader.to_bytes()
