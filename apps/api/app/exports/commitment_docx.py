"""The buyer's « acte d'engagement » in Word: read as pieces, then filled in place (ADR-098).

Reading gives the rules (:mod:`app.domain.commitment`) every passage, blank and box in the order of
the document; writing puts a value in a blank or ticks a box. Whatever the way the buyer left the
blank (an empty cell, dots, a label and nothing after), **its own text never changes**: a value
replaces dots, fills an empty cell or is added after a label, in the font already there.
"""

import copy
import io
import re
from collections.abc import Iterator, Sequence
from dataclasses import dataclass

from docx import Document
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.oxml.xmlchemy import BaseOxmlElement

from app.exports.commitment_read import (
    BOX,
    BOX_CHARS,
    LEADER,
    LINE,
    UNIT,
    CellPlace,
    CellRead,
    Paragraph,
    PieceReader,
    Spot,
    fill_act,
)

__all__ = ["ActReader", "fill_act"]

W14 = "http://schemas.microsoft.com/office/word/2010/wordml"
_BOX_SYMBOLS = {0x6F, 0x71, 0x72, 0xA8, 0x2A, 0x30}  # empty boxes of the Wingdings fonts
_TICK_SYMBOL = "F0FE"  # the ticked box of Wingdings
_TICKED = "☒"
_EMU_A_POINT = 12_700
_BOX_POINTS = 24  # a picture smaller than this, alone in its cell, is a box drawn as a picture
_POINTS = re.compile(r"(?:width|height):([\d.]+)pt")


# ---------- the text of a paragraph, and where each character is ----------------------------


Styles = frozenset[str]  # the styles whose tabs draw dots or a line


@dataclass
class _Char:
    """A stretch of the paragraph's text: the ``w:t`` it is in, or the element of a box."""

    start: int
    end: int
    node: BaseOxmlElement
    is_text: bool


class _Paragraph:
    def __init__(self, p: BaseOxmlElement, styles: Styles = frozenset()) -> None:
        self.p = p
        self.chars: list[_Char] = []
        parts: list[str] = []
        size = 0
        ruled = _ruled(p, styles)
        for node, text, is_text in _runs_text(p):
            if ruled and text == "\t":
                text = LINE
            self.chars.append(_Char(size, size + len(text), node, is_text))
            parts.append(text)
            size += len(text)
        self.text = "".join(parts)

    def node_at(self, position: int) -> _Char:
        return next(c for c in self.chars if c.start <= position < c.end)

    def dots(self, start: int, end: int) -> Spot:
        return _Dots(self, start, end)

    def box(self, start: int, end: int) -> Spot:
        return _Box(self, start, end)

    def after(self) -> Spot:
        return _After(self)

    def inside(self) -> Spot:
        return _Below(self.p)


def _in_wingdings(run: BaseOxmlElement) -> bool:
    fonts = run.find(f"{qn('w:rPr')}/{qn('w:rFonts')}")
    return fonts is not None and any("Wingdings" in v for v in fonts.attrib.values())


def _small_picture(node: BaseOxmlElement) -> bool:
    sizes = [
        int(e.get(side) or 0) / _EMU_A_POINT
        for e in node.iter()
        if e.tag.endswith("}extent")
        for side in ("cx", "cy")
    ]
    for shape in node.iter():
        if shape.tag.startswith("{urn:schemas-microsoft-com:vml}"):  # the pictures of old files
            sizes += [float(n) for n in _POINTS.findall(shape.get("style") or "")]
    return bool(sizes) and max(sizes) <= _BOX_POINTS


_STOPS = f"{qn('w:pPr')}/{qn('w:tabs')}/{qn('w:tab')}"


def _draws(element: BaseOxmlElement) -> bool:
    leaders = [tab.get(qn("w:leader")) for tab in element.findall(_STOPS)]
    return any(leader not in (None, "none") for leader in leaders)


def _ruled(p: BaseOxmlElement, styles: Styles) -> bool:
    """Whether the tabs of a paragraph draw dots or a line (its own stops, or its style's)."""
    named = p.find(f"{qn('w:pPr')}/{qn('w:pStyle')}")
    return _draws(p) or (named is not None and named.get(qn("w:val")) in styles)


def _drawn_box(node: BaseOxmlElement) -> bool:
    """A form field to tick, or the small picture of an empty box."""
    if node.tag == qn("w:fldChar"):
        return node.find(f".//{qn('w:checkBox')}") is not None
    return node.tag in (qn("w:drawing"), qn("w:pict")) and _small_picture(node)


def _runs_text(p: BaseOxmlElement) -> Iterator[tuple[BaseOxmlElement, str, bool]]:
    """(element, its text, whether it is a ``w:t``) in order, text boxes left out."""
    for child in p.iterchildren():
        if child.tag == qn("w:r"):
            for node in child.iterchildren():
                if node.tag == qn("w:t"):
                    text = node.text or ""
                    if _in_wingdings(child):  # « ¨ » is an empty box in that font
                        text = text.replace("¨", BOX).replace("\uf0a8", BOX)
                    if text:
                        yield node, text, True
                elif node.tag == qn("w:tab"):
                    yield node, "\t", False
                elif node.tag in (qn("w:br"), qn("w:cr")):
                    yield node, "\n", False
                elif node.tag == qn("w:noBreakHyphen"):
                    yield node, "-", False
                elif node.tag == qn("w:sym"):
                    code = int(node.get(qn("w:char")) or "0", 16) & 0xFF
                    yield node, BOX if code in _BOX_SYMBOLS else " ", False
                elif _drawn_box(node):
                    yield node, BOX, False
        elif child.tag == qn("w:sdt"):
            box = child.find(f".//{{{W14}}}checkbox")
            content = child.find(qn("w:sdtContent"))
            if box is not None:
                yield child, BOX, False
            elif content is not None:
                yield from _runs_text(content)
        elif child.tag in (qn("w:hyperlink"), qn("w:ins"), qn("w:smartTag"), qn("w:fldSimple")):
            yield from _runs_text(child)


def _run_of(node: BaseOxmlElement) -> BaseOxmlElement:
    while node.tag != qn("w:r"):
        node = node.getparent()
    return node


def _set_text(node: BaseOxmlElement, text: str) -> None:
    node.text = text
    node.set("{http://www.w3.org/XML/1998/namespace}space", "preserve")


def _new_run(
    value: str, like: BaseOxmlElement | None, todo: bool, fallback_size: int | None = None
) -> BaseOxmlElement:
    """A run saying ``value`` in the font of ``like`` (an ``w:rPr``), yellow when to complete."""
    run = OxmlElement("w:r")
    r_pr = copy.deepcopy(like) if like is not None else OxmlElement("w:rPr")
    r_pr.tag = qn("w:rPr")
    for tag in ("w:highlight", "w:vanish", "w:ins", "w:del"):
        for old in r_pr.findall(qn(tag)):
            r_pr.remove(old)
    if fallback_size is not None:
        for old in r_pr.findall(qn("w:sz")) + r_pr.findall(qn("w:szCs")):
            r_pr.remove(old)
        size = OxmlElement("w:sz")
        size.set(qn("w:val"), str(fallback_size))
        r_pr.append(size)
    if todo:
        shade = OxmlElement("w:highlight")
        shade.set(qn("w:val"), "yellow")
        sized = r_pr.find(qn("w:szCs"))
        sized = sized if sized is not None else r_pr.find(qn("w:sz"))
        if sized is not None:
            sized.addnext(shade)
        else:
            r_pr.append(shade)
    if len(r_pr):
        run.append(r_pr)
    text = OxmlElement("w:t")
    _set_text(text, value)
    run.append(text)
    return run


# ---------- the places to write ------------------------------------------------------------


class _Dots(Spot):
    """« Nom : ………… »: the dots leave, the value takes their place."""

    def __init__(self, paragraph: _Paragraph, start: int, end: int) -> None:
        self.paragraph, self.start, self.end = paragraph, start, end

    def write(self, value: str, todo: bool) -> None:
        text, end = self.paragraph.text, self.end
        inside = [c for c in self.paragraph.chars if c.end > self.start and c.start < end]
        first, run = inside[0], _run_of(inside[0].node)
        before = "" if self.start == 0 or text[self.start - 1].isspace() else " "
        after = " " if text[end : end + 1].isalnum() else ""
        r_pr = run.find(qn("w:rPr"))
        # what comes after the dots in the same run goes after the value
        follow, rest = list(first.node.itersiblings()), ""
        if first.is_text:  # a blank further in the same text was written first: it left the text
            own = first.node.text or ""
            head, rest = own[: self.start - first.start], own[end - first.start :]
            _set_text(first.node, head + before if head else head)
            before = "" if head else before
            rest, after = (after + rest, "") if rest else (rest, after)
        else:
            run.remove(first.node)
        for char in inside[1:]:
            if char.is_text:
                _set_text(char.node, (char.node.text or "")[max(0, end - char.start) :])
            elif (parent := char.node.getparent()) is not None:
                follow = [n for n in follow if n is not char.node]
                parent.remove(char.node)
        made = _new_run(before + value + after, r_pr, todo)
        run.addnext(made)
        if rest or follow:
            last = OxmlElement("w:r")
            if r_pr is not None:
                last.append(copy.deepcopy(r_pr))
            if rest:
                words_after = OxmlElement("w:t")
                _set_text(words_after, rest)
                last.append(words_after)
            for sibling in follow:
                last.append(sibling)
            made.addnext(last)


class _Below(Spot):
    """An empty paragraph under « [Indiquer le nom commercial… ] »."""

    def __init__(self, p: BaseOxmlElement) -> None:
        self.p = p

    def write(self, value: str, todo: bool) -> None:
        self.p.append(_new_run(value, _mark_of(self.p), todo))


class _After(Spot):
    """« Adresse : » and nothing after it: the value is added at the end of the label."""

    def __init__(self, paragraph: _Paragraph) -> None:
        self.paragraph = paragraph

    def write(self, value: str, todo: bool) -> None:
        text = self.paragraph.text.rstrip()
        gap = "" if self.paragraph.text[-1:].isspace() and text.endswith(":") else " "
        colon = "" if text.endswith(":") else " :"
        last = [c for c in self.paragraph.chars if c.is_text][-1]
        run = _run_of(last.node)
        run.addnext(_new_run(f"{colon}{gap}{value}", run.find(qn("w:rPr")), todo))


def _mark_of(p: BaseOxmlElement) -> BaseOxmlElement | None:
    """The font of the end of a paragraph: the one a person typing there would get."""
    p_pr = p.find(qn("w:pPr"))
    return p_pr.find(qn("w:rPr")) if p_pr is not None else None


class _Cell(Spot):
    """An empty cell, or one that only holds dots or a unit (« € », « % »)."""

    def __init__(self, tc: BaseOxmlElement, styles: Styles = frozenset()) -> None:
        self.tc, self.styles = tc, styles

    def write(self, value: str, todo: bool) -> None:
        paragraphs = self.tc.findall(qn("w:p"))
        p = next((p for p in paragraphs if self._read(p).text.strip()), paragraphs[0])
        held = self._read(p)
        if dots := LEADER.search(held.text):
            _Dots(held, dots.start(), dots.end()).write(value, todo)
            return
        p_pr, like = p.find(qn("w:pPr")), _mark_of(p)
        first = p.find(qn("w:r"))
        if first is not None and first.find(qn("w:rPr")) is not None:
            like = first.find(qn("w:rPr"))
        size = like.find(qn("w:sz")) if like is not None else None
        small = size is not None and int(size.get(qn("w:val")) or 20) < 12  # a spacer line
        made = _new_run(
            value + (" " if held.text.strip() else ""), like, todo, 18 if small else None
        )
        if p_pr is not None:
            p_pr.addnext(made)
        else:
            p.insert(0, made)

    def _read(self, p: BaseOxmlElement) -> _Paragraph:
        return _Paragraph(p, self.styles)

    def tick(self) -> None:
        self.write("X", False)


class _Box(Spot):
    def __init__(self, paragraph: _Paragraph, position: int, end: int = 0) -> None:
        self.paragraph, self.position, self.end = paragraph, position, end or position + 1

    def tick(self) -> None:
        char = self.paragraph.node_at(self.position)
        node = char.node
        if self.paragraph.text[self.position] == "[":
            self._tick_brackets()
        elif char.is_text:
            at, text = self.position - char.start, node.text or ""
            mark = _TICKED if text[at] in BOX_CHARS else "þ"  # the ticked box of Wingdings
            _set_text(node, text[:at] + mark + text[at + 1 :])
        elif node.tag == qn("w:sym"):
            node.set(qn("w:char"), _TICK_SYMBOL)
            node.set(qn("w:font"), "Wingdings")
        elif node.tag == qn("w:fldChar"):
            box = node.find(f".//{qn('w:checkBox')}")
            for old in box.findall(qn("w:checked")):
                box.remove(old)
            checked = OxmlElement("w:checked")
            box.append(checked)
        elif node.tag == qn("w:sdt"):
            self._tick_control(node)
        else:  # a picture of an empty box
            run = _run_of(node)
            run.addnext(_new_run(_TICKED, None, False, 20))
            run.getparent().remove(run)

    def _tick_brackets(self) -> None:
        """« [ ] » → « [X] », wherever its characters are."""
        value = "[X]"
        for char in self.paragraph.chars:
            if char.end <= self.position or char.start >= self.end or not char.is_text:
                continue
            own = char.node.text or ""
            head = own[: max(0, self.position - char.start)]
            _set_text(char.node, head + value + own[self.end - char.start :])
            value = ""

    @staticmethod
    def _tick_control(sdt: BaseOxmlElement) -> None:
        box = sdt.find(f".//{{{W14}}}checkbox")
        state = box.find(f"{{{W14}}}checked")
        if state is None:
            state = box.makeelement(f"{{{W14}}}checked", {})
            box.insert(0, state)
        state.set(f"{{{W14}}}val", "1")
        ticked = box.find(f"{{{W14}}}checkedState")
        code = ticked.get(f"{{{W14}}}val") if ticked is not None else None
        for text in sdt.iter(qn("w:t")):
            text.text = chr(int(code, 16)) if code else _TICKED
            break


# ---------- reading ------------------------------------------------------------------------


def _merged_below(tc: BaseOxmlElement) -> bool:
    merge = tc.find(f"{qn('w:tcPr')}/{qn('w:vMerge')}")
    return merge is not None and merge.get(qn("w:val")) != "restart"


def _span(tc: BaseOxmlElement) -> int:
    span = tc.find(f"{qn('w:tcPr')}/{qn('w:gridSpan')}")
    return int(span.get(qn("w:val")) or 1) if span is not None else 1


def _children(element: BaseOxmlElement, tag: str) -> Iterator[BaseOxmlElement]:
    """The ``tag`` children, those inside a content control included."""
    for child in element.iterchildren():
        if child.tag == qn(tag):
            yield child
        elif child.tag == qn("w:sdt") and (content := child.find(qn("w:sdtContent"))) is not None:
            yield from _children(content, tag)


class _CellOf:
    """A cell of a Word table, for the shared reader."""

    def __init__(self, tc: BaseOxmlElement, styles: Styles) -> None:
        self.tc, self.styles = tc, styles

    def paragraphs(self) -> Sequence[Paragraph]:
        return [_Paragraph(p, self.styles) for p in _children(self.tc, "w:p")]

    def spot(self) -> Spot:
        return _Cell(self.tc, self.styles)


class ActReader(PieceReader):
    """The act of a Word file."""

    def __init__(self, data: bytes) -> None:
        super().__init__()
        self.doc = Document(io.BytesIO(data))
        self.styles = frozenset(
            style.get(qn("w:styleId"))
            for style in self.doc.styles.element.iter(qn("w:style"))
            if _draws(style)
        )
        self._blocks(self.doc.element.body)

    def _read(self, p: BaseOxmlElement) -> _Paragraph:
        return _Paragraph(p, self.styles)

    def _blocks(self, element: BaseOxmlElement) -> None:
        paragraphs: list[Paragraph] = []
        for child in element.iterchildren():
            if child.tag == qn("w:p"):
                paragraphs.append(self._read(child))
                continue
            self._paragraphs(paragraphs)
            paragraphs = []
            if child.tag == qn("w:tbl"):
                self._table([self._read_row(tr) for tr in _children(child, "w:tr")])
            elif (content := child.find(qn("w:sdtContent"))) is not None:
                self._blocks(content)
        self._paragraphs(paragraphs)

    def _more(self, paragraph: Paragraph) -> None:
        """The text boxes a paragraph holds."""
        assert isinstance(paragraph, _Paragraph)
        for box in paragraph.p.iter(qn("w:txbxContent")):
            if not any(a.tag.endswith("}Fallback") for a in box.iterancestors()):
                self._blocks(box)

    def _nested(self, cell: CellPlace) -> bool:
        assert isinstance(cell, _CellOf)
        if cell.tc.find(qn("w:tbl")) is None:
            return False
        self._blocks(cell.tc)
        return True

    def _read_row(self, tr: BaseOxmlElement) -> list[CellRead]:
        cells, column = [], 0
        for tc in _children(tr, "w:tc"):
            start, column = column, column + _span(tc)
            if _merged_below(tc):
                continue
            nested = tc.find(f".//{qn('w:tbl')}") is not None
            texts = [self._read(p).text for p in tc.iter(qn("w:p"))]
            text = " ".join(" ".join(texts).split())
            bare = "".join(c for c in text if c != BOX and c not in BOX_CHARS).strip()
            picture = any(True for _ in tc.iter(qn("w:drawing"), qn("w:pict")))
            has_box = text != bare and (BOX in text or any(c in text for c in BOX_CHARS))
            empty = (
                not nested
                and not has_box
                and not picture
                and bool(UNIT.match(LEADER.sub("", bare)))
            )
            box = has_box and not bare
            cells.append(
                CellRead(_CellOf(tc, self.styles), start, bare, empty, box, box and picture)
            )
        return cells

    def to_bytes(self) -> bytes:
        out = io.BytesIO()
        self.doc.save(out)
        return out.getvalue()
