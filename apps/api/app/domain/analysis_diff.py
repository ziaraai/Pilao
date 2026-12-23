"""What a new analysis changes of the one before, without any AI (ADR-077).

A model never writes the same sheet twice: a text said otherwise, a requirement cut in two are
not changes. A date, an amount, a number are; so is an item that nothing of the other sheet
speaks of.
"""

import re
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Any, Literal

from app.domain import framework_amounts
from app.domain.assistant import euros, long_day
from app.domain.dce import normalize
from app.domain.deadlines import PARIS, parse_datetime
from app.domain.page_search import stems

Row = dict[str, Any]
SAME = 0.5  # of their words in common: the same thing, said otherwise
LINES = 8  # told in a conversation: the screen has them all


@dataclass(frozen=True)
class Change:
    kind: Literal["new", "changed", "gone"]
    label: str
    before: str | None
    after: str | None
    source: Row | None  # the page of what is read now; of what was, when it is gone


# ---------- the same thing, or not ---------------------------------------------------------


def _numbers(text: str) -> set[str]:
    return set(re.findall(r"\d+", text))


def _words(text: str) -> set[str]:
    words = set(stems(text)) if normalize(text) else set()
    return {w for w in words if not any(c.isdigit() for c in w)} or words


def _alike(one: str, other: str) -> float:
    a, b = _words(one), _words(other)
    if not a or not b:
        return float(normalize(one) == normalize(other))
    common = len(a & b)
    # « Vitrerie » and « Vitrerie intérieure trimestrielle »: all the words of the shorter one
    return max(common / len(a | b), 0.9 * (common == min(len(a), len(b))))


def _other_numbers(one: str, other: str) -> bool:
    """Each has a number the other does not: « 100 € » and « 250 € »."""
    a, b = _numbers(one), _numbers(other)
    return bool(a - b) and bool(b - a)


# ---------- how a value reads --------------------------------------------------------------


def _day(value: Any) -> str | None:
    at = parse_datetime(value) if isinstance(value, str) else None
    if at is None:
        return str(value) if value else None
    local = at.astimezone(PARIS)
    day = long_day(local.date())
    return day if len(str(value).strip()) == 10 else f"{day} à {local.strftime('%H:%M')}"


def _written(value: Any) -> str | None:
    text = str(value).strip() if value is not None else ""
    return text or None


def _field(value: Any, how: Callable[[Any], str | None] = _written) -> tuple[str | None, Any]:
    if not isinstance(value, dict):
        return None, None
    return how(value.get("value")), value.get("source")


def _amount(data: Row) -> tuple[str | None, Any]:
    written = (data.get("key_info") or {}).get("estimated_amount_eur_ht")
    text, source = _field(
        written, lambda v: f"{euros(round(v * 100))} HT" if isinstance(v, int | float) else None
    )
    if text:
        return text, source
    frame = framework_amounts.from_analysis(data)
    if frame is None:
        return None, None
    return framework_amounts.describe(frame, standalone=True), frame.source


def _visit(data: Row) -> tuple[str | None, Any]:
    visit = data.get("site_visit") or {}
    days = [d for d in map(_day, sorted(visit.get("dates") or [])) if d]
    if visit.get("mandatory") is None and not days and not visit.get("details"):
        return None, None
    word = {True: "obligatoire", False: "pas obligatoire", None: "facultative ou non précisée"}
    return ", ".join([word[visit.get("mandatory")], *days]), visit.get("source")


def _pages(data: Row) -> tuple[str | None, Any]:
    asked = data.get("memoir_requirements") or {}
    pages = asked.get("max_pages")
    return (f"{pages} pages au plus" if pages else None), asked.get("source")


def _rubrics(data: Row) -> list[tuple[str, str | None, Any, bool]]:
    """Each rubric as (name, what it says, its page, whether any difference counts)."""
    info = data.get("key_info") or {}
    return [
        ("Date limite", *_field(info.get("submission_deadline"), _day), True),
        ("Questions", *_field(data.get("questions_deadline"), _day), True),
        ("Montant", *_amount(data), True),
        ("Durée", *_field(info.get("duration")), False),
        ("Visite", *_visit(data), True),
        ("Procédure", *_field(info.get("procedure")), False),
        ("Acheteur", *_field(info.get("buyer_name")), False),
        ("Objet", *_field(info.get("title")), False),
        ("Plateforme de dépôt", *_field(info.get("submission_platform")), False),
        ("Pages du mémoire", *_pages(data), True),
    ]


def _lot(row: Row) -> str:
    number = str(row.get("number") or "").strip()
    name = number if not number or number.lower().startswith("lot") else f"Lot {number}"
    return " : ".join(x for x in (name, row.get("title")) if x)


def _criterion(row: Row) -> str:
    weight = row.get("weight_pct")
    share = f" : {weight:g} %".replace(".", ",") if isinstance(weight, int | float) else ""
    return f"{row.get('name')}{share}"


def _plain(row: Row) -> str:
    return " : ".join(str(row[k]) for k in ("title", "name", "text") if row.get(k))


def _bare(row: Row) -> str:
    return str(row.get("text") or row.get("name") or row.get("title") or "")


def _outline(data: Row) -> list[Row]:
    asked = data.get("memoir_requirements") or {}
    return [
        {"text": title, "source": asked.get("source")}
        for title in asked.get("imposed_outline") or []
    ]


# ---------- two sheets ---------------------------------------------------------------------


def _rows(
    label: str,
    before: Sequence[Row],
    after: Sequence[Row],
    shown: Callable[[Row], str],
    compared: Callable[[Row], str],
) -> list[Change]:
    pairs = sorted(
        (
            (_alike(compared(old), compared(new)), i, j)
            for i, old in enumerate(before)
            for j, new in enumerate(after)
        ),
        key=lambda p: (-p[0], p[1], p[2]),
    )
    of_new: dict[int, int] = {}
    known_old: set[int] = set()
    known_new: set[int] = set()
    for score, i, j in pairs:
        if score < SAME:
            break
        if i not in of_new.values() and j not in of_new:
            of_new[j] = i
        known_old.add(i)  # cut in two or put together by the model: still there
        known_new.add(j)
    out = []
    for j, new in enumerate(after):
        if j not in known_new:
            out.append(Change("new", label, None, shown(new), new.get("source")))
        elif j in of_new and _other_numbers(shown(before[of_new[j]]), shown(new)):
            old = before[of_new[j]]
            out.append(Change("changed", label, shown(old), shown(new), new.get("source")))
    out += [
        Change("gone", label, shown(old), None, old.get("source"))
        for i, old in enumerate(before)
        if i not in known_old
    ]
    return out


def compare(before: Row, after: Row) -> list[Change]:
    """What the sheet ``after`` says that ``before`` did not, the most urgent first."""
    out: list[Change] = []
    for old, new in zip(_rubrics(before), _rubrics(after), strict=True):
        label, was, old_source, strict = old
        _, now, source, _ = new
        if was == now:
            continue
        if was is None or now is None:
            kind: Literal["new", "gone"] = "new" if was is None else "gone"
            out.append(Change(kind, label, was, now, source if now else old_source))
        elif strict or _alike(was, now) < SAME or _other_numbers(was, now):
            out.append(Change("changed", label, was, now, source))
    was_lots, now_lots = ((d.get("key_info") or {}).get("lots") for d in (before, after))
    lists: list[tuple[str, Any, Any, Callable[[Row], str], Callable[[Row], str]]] = [
        ("Lot", was_lots, now_lots, _lot, _bare),
        (
            "Critère de notation",
            before.get("award_criteria"),
            after.get("award_criteria"),
            _criterion,
            _bare,
        ),
        (
            "Pièce à fournir",
            before.get("required_documents"),
            after.get("required_documents"),
            _plain,
            _bare,
        ),
        ("Chapitre imposé du mémoire", _outline(before), _outline(after), _plain, _bare),
        (
            "Exigence du CCTP",
            before.get("requirements"),
            after.get("requirements"),
            _plain,
            _bare,
        ),
        (
            "Point de vigilance",
            before.get("watch_points"),
            after.get("watch_points"),
            _plain,
            _bare,
        ),
    ]
    for label, was_rows, now_rows, shown, compared in lists:
        out += _rows(label, was_rows or [], now_rows or [], shown, compared)
    return out


# ---------- told ---------------------------------------------------------------------------


def where(source: Row | None) -> str:
    """« (RC.pdf, page 4) » after what it says."""
    if not source or not source.get("file"):
        return ""
    page = source.get("page")
    name = str(source["file"]).rsplit("/", 1)[-1]
    return f" ({name}, page {page})" if page else f" ({name})"


def _lower(label: str) -> str:
    return label[:1].lower() + label[1:]


def line(change: Change) -> str:
    page = where(change.source)
    if change.kind == "changed":
        return f"{change.label} : {change.after}, avant c'était {change.before}{page}"
    if change.kind == "new":
        return f"Nouveau, {_lower(change.label)} : {change.after}{page}"
    return f"N'y est plus, {_lower(change.label)} : {change.before}"


def told(changes: Sequence[Change]) -> str:
    """In a few lines, for a conversation."""
    if not changes:
        return "Rien n'a changé par rapport à l'analyse d'avant."
    lines = ["Ce qui a changé :", *(f"- {line(c)}" for c in changes[:LINES])]
    more = len(changes) - LINES
    if more > 0:
        word = "autre changement" if more == 1 else "autres changements"
        lines.append(f"Et {more} {word} dans l'analyse.")
    return "\n".join(lines)
