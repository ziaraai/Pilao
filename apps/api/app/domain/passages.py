"""The passages of a chapter: what one touches on the screen to have it changed (ADR-078).

A title, a paragraph, one line of a list, a table. The page cuts the text the same way
(``apps/web/lib/passages.ts``): a passage is known by its own words and its place. Only the
passages named by an edit change; every other character of the chapter stays.
"""

import re
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal

Shape = Literal["title", "heading", "item", "table", "paragraph"]
Action = Literal["replace", "remove", "add_after"]

_HEADING = re.compile(r"#{1,6}\s+")
_ITEM = re.compile(r"\s*(?:[-*•]|\d+[.)])\s+")
_TABLE_RULE = re.compile(r"\s*\|?\s*:?-{3,}:?\s*(\|\s*:?-{3,}:?\s*)*\|?\s*$")


@dataclass(frozen=True)
class Passage:
    start: int
    end: int
    text: str
    shape: Shape


@dataclass(frozen=True)
class Edit:
    passage: str  # the words of the passage when it was read
    index: int  # and its place, when two passages say the same
    action: Action
    text: str = ""


@dataclass(frozen=True)
class Piece:
    """What an edit did: enough to show it and to take it back."""

    before: str
    after: str


def passages(markdown: str) -> list[Passage]:
    lines: list[tuple[int, str]] = []
    at = 0
    for line in markdown.split("\n"):
        lines.append((at, line))
        at += len(line) + 1
    out: list[Passage] = []

    def add(first: int, last: int, shape: Shape) -> None:
        start = lines[first][0]
        end = lines[last][0] + len(lines[last][1].rstrip())
        out.append(Passage(start, end, markdown[start:end], shape))

    def is_table(i: int) -> bool:
        return (
            lines[i][1].strip().startswith("|")
            and i + 1 < len(lines)
            and _TABLE_RULE.match(lines[i + 1][1]) is not None
        )

    i = 0
    while i < len(lines):
        line = lines[i][1]
        first = i
        if not line.strip():
            i += 1
            continue
        if _HEADING.match(line):
            add(first, i, "heading" if out else "title")  # the planned title opens the chapter
        elif is_table(i):
            i += 1
            while i + 1 < len(lines) and lines[i + 1][1].strip().startswith("|"):
                i += 1
            add(first, i, "table")
        elif _ITEM.match(line):
            add(first, i, "item")
        else:
            while i + 1 < len(lines):
                following = lines[i + 1][1]
                if (
                    not following.strip()
                    or _HEADING.match(following)
                    or _ITEM.match(following)
                    or is_table(i + 1)
                ):
                    break
                i += 1
            add(first, i, "paragraph")
        i += 1
    return out


def locate(found: Sequence[Passage], text: str, index: int) -> int | None:
    """Where this passage is now; None when it changed, or when two others say the same."""
    if 0 <= index < len(found) and found[index].text == text:
        return index
    same = [i for i, p in enumerate(found) if p.text == text]
    return same[0] if len(same) == 1 else None


def _shaped(text: str, passage: Passage) -> str:
    """The new words in the form of the passage: a line of a list stays one, a title too."""
    text = text.strip("\n").rstrip()
    form = {"item": _ITEM, "heading": _HEADING}.get(passage.shape)
    own = form.match(passage.text) if form else None
    if form is None or own is None or form.match(text):
        return text
    return own.group() + text.lstrip()


def rewrite(markdown: str, edits: Sequence[Edit]) -> tuple[str, list[Piece]] | None:
    """The chapter with these edits and nothing else changed; None when a passage is not there
    any more. The planned title is never touched; an edit that changes nothing is dropped."""
    found = passages(markdown)
    placed: dict[int, Edit] = {}
    for edit in edits:
        i = locate(found, edit.passage, edit.index)
        if i is None:
            return None
        if found[i].shape == "title" and edit.action != "add_after":
            continue
        placed[i] = edit  # said twice: the last word
    out, pieces = markdown, []
    for i in sorted(placed, reverse=True):
        edit, passage = placed[i], found[i]
        if edit.action == "remove":
            new, end = "", passage.end
            if out[end : end + 1] == "\n":
                end += 1
            out = out[: passage.start] + out[end:]
        elif edit.action == "add_after":
            new = _shaped(edit.text, passage) if passage.shape == "item" else edit.text.strip()
            if not new:
                continue
            gap = "\n" if passage.shape == "item" else "\n\n"
            out = out[: passage.end] + gap + new + out[passage.end :]
        else:
            new = _shaped(edit.text, passage)
            if not edit.text.strip() or new == passage.text:
                continue
            out = out[: passage.start] + new + out[passage.end :]
        pieces.append(Piece("" if edit.action == "add_after" else passage.text, new))
    return re.sub(r"\n{3,}", "\n\n", out).strip("\n"), pieces[::-1]


def revert(markdown: str, pieces: Sequence[Piece]) -> str | None:
    """The chapter with these pieces taken back, the rest as it is now; None when one cannot be
    found again (changed since, or removed from a text that has moved)."""
    out = markdown
    for piece in pieces:
        if not piece.after or out.count(piece.after) != 1:
            return None
        at = out.index(piece.after)
        end = at + len(piece.after)
        if not piece.before and out[end : end + 1] == "\n":
            end += 1
        out = out[:at] + piece.before + out[end:]
    return re.sub(r"\n{3,}", "\n\n", out).strip("\n")
