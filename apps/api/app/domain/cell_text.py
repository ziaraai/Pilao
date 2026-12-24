"""What a cell of a workbook shows on a French computer: its value through its number format
(« 1 234,50 € », « 15/01/2027 », « 20 % »). A format Pilao does not know gives the plain value,
never an error."""

import math
import re
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from app.domain.assistant import DAYS, MONTHS

THIN = "\u202f"  # between the thousands: it never breaks a line
_HUGE = 10**21
_SHORT_MONTHS = (
    *("janv.", "févr.", "mars", "avr.", "mai", "juin"),
    *("juil.", "août", "sept.", "oct.", "nov.", "déc."),
)
_PIECE = re.compile(
    r"""
    "(?P<quoted>[^"]*)"                 # « "€" »
  | \\(?P<escaped>.)                    # « \  »
  | [_*].                               # a space as wide as a sign, a filling
  | \[\$(?P<money>[^\-\]]*)[^\]]*\]     # « [$€-40C] »
  | \[(?P<elapsed>h+|m+|s+)\]           # « [h] »: hours beyond a day
  | \[[^\]]*\]                          # a colour, a condition, a language
  | (?P<ampm>AM/PM|A/P)
  | (?P<sign>.)
    """,
    re.VERBOSE | re.IGNORECASE | re.DOTALL,
)


@dataclass(frozen=True)
class _Piece:
    kind: str  # text, elapsed, ampm or sign
    text: str


def _pieces(section: str) -> list[_Piece]:
    out = []
    for found in _PIECE.finditer(section):
        for kind in ("quoted", "escaped", "money"):
            if found[kind] is not None:
                out.append(_Piece("text", found[kind]))
        for kind in ("elapsed", "ampm", "sign"):
            if found[kind] is not None:
                out.append(_Piece(kind, found[kind]))
    return out


def _sections(how: str) -> list[str]:
    """Its parts: above zero, below, zero, text. A « ; » between quotes separates nothing."""
    return [s for s in re.findall(r'(?:"[^"]*"|\\.|[^;"\\])*', how) if s] or [""]


# ---------- the numbers --------------------------------------------------------------------


def plain(value: Any) -> str:
    """The number as it is, with a French comma and without the noise of the computer
    (0.1 + 0.2 is 0,3)."""
    number = Decimal(f"{value:.15g}") if isinstance(value, float) else Decimal(str(value))
    text = format(number, "f")
    if "." in text:
        text = text.rstrip("0").rstrip(".")
    return text.replace(".", ",") or "0"


def _digits(number: Decimal, whole: str, decimals: str, thousands: bool) -> str:
    places = Decimal(1).scaleb(-len(decimals))
    text = format(number.quantize(places, rounding=ROUND_HALF_UP), "f")
    left, _, right = text.partition(".")
    kept = len(decimals.rstrip("#"))  # « # » shows a figure only when there is one
    while len(right) > kept and right.endswith("0"):
        right = right[:-1]
    left = left.zfill(whole.count("0"))
    if not whole.count("0") and left == "0" and right:
        left = ""
    if thousands:
        left = f"{int(left or 0):,}".replace(",", THIN) if len(left) > 3 else left
    return left + (f",{right}" if right else "")


def _number(value: Any, section: str, bare: bool) -> str | None:
    """None: this format is not one Pilao knows."""
    pieces = _pieces(section)
    signs = "".join(p.text for p in pieces if p.kind == "sign")
    if re.search(r"[0-9#?]\s*/\s*[0-9#?]", signs) or "[" in signs:  # a fraction
        return None
    number = Decimal(str(value)) if not isinstance(value, float) else Decimal(f"{value:.15g}")
    if bare:  # a section of its own for the negatives says its sign itself
        number = abs(number)
    number *= Decimal(100) ** signs.count("%")
    body = re.search(r"[0#?](?:[0#?,.]*[0#?])?,*(?:E[+-]0+)?", signs, re.IGNORECASE)
    if body is None:  # only words: « "sans objet" »
        return "".join(p.text for p in pieces).strip()
    mask, power = body.group(), ""
    if found := re.search(r"E[+-](0+)$", mask, re.IGNORECASE):
        exponent = number.adjusted() if number else 0
        number = number.scaleb(-exponent)
        power = f"E{'-' if exponent < 0 else '+'}{abs(exponent):0{len(found[1])}d}"
        mask = mask[: found.start()]
    scale = len(mask) - len(mask.rstrip(","))
    number /= Decimal(1000) ** scale
    whole, _, decimals = mask.rstrip(",").partition(".")
    if "0" not in mask and "#" not in mask:  # « "-"?? »: the zero of an accountant
        shown = ""
    else:
        size = _digits(abs(number), whole.replace(",", ""), decimals, "," in whole)
        negative = number < 0 and any(c in "123456789" for c in size)
        shown = ("-" if negative else "") + size + power
    out, seen, placed = [], 0, False
    for piece in pieces:
        if piece.kind != "sign":
            out.append(piece.text)
            continue
        if body.start() <= seen < body.end():
            if not placed:
                out.append(shown)
                placed = True
        else:
            out.append(piece.text)
        seen += 1
    text = "".join(out)
    text = re.sub(r"(?<=\d)%", " %", text)
    # the sign comes first: « -€ 12,00 », as Excel writes it
    if "-" in shown and text.find("-") > 0:
        text = "-" + text.replace("-", "", 1)
    return text.strip()


# ---------- the days and the hours ----------------------------------------------------------

_DATE_MASK = re.compile(r"y+|m+|d+|h+|s+(?:[.,]0+)?|.", re.IGNORECASE | re.DOTALL)


def _is_date(section: str) -> bool:
    signs = "".join(p.text for p in _pieces(section) if p.kind in ("sign", "elapsed"))
    # « 0.00 €/m² »: digits, so its letters are words
    digits = re.search(r"[0#]", re.sub(r"s[.,]0+", "s", signs, flags=re.IGNORECASE))
    return digits is None and re.search(r"[ymdhs]", signs, re.IGNORECASE) is not None


def _moment(value: datetime, section: str, elapsed: timedelta | None) -> str:
    # the short date follows the computer: day first in France
    if section.split(";")[0].strip().lower() in ("mm-dd-yy", "m/d/yy", "m/d/yyyy"):
        return value.strftime("%d/%m/%Y")
    pieces = _pieces(section)
    half = any(p.kind == "ampm" for p in pieces)
    tokens: list[_Piece] = []
    run = ""
    for piece in [*pieces, _Piece("end", "")]:  # the letters side by side are one mask
        if piece.kind == "sign":
            run += piece.text
            continue
        tokens += [_Piece("mask", t) for t in _DATE_MASK.findall(run)]
        run = ""
        tokens.append(piece)
    out: list[str] = []
    for i, token in enumerate(tokens):
        mask = token.text.lower()
        if token.kind == "text":
            out.append(token.text)
        elif token.kind == "ampm":
            out.append("AM" if value.hour < 12 else "PM")
        elif token.kind == "elapsed":
            whole = (
                elapsed
                if elapsed is not None
                else timedelta(hours=value.hour, minutes=value.minute)
            )
            seconds = int(whole.total_seconds())
            out.append(str(seconds // {"h": 3600, "m": 60, "s": 1}[mask[0]]).zfill(len(mask)))
        elif token.kind == "mask":
            out.append(_part(value, mask, token.text, _minutes(tokens, i), half))
    return "".join(out).strip()


def _minutes(tokens: list[_Piece], at: int) -> bool:
    """« m » is a month, but beside an hour or a second it is a minute."""

    def near(others: list[_Piece]) -> str:
        words = (t.text.lower() for t in others if t.kind in ("mask", "elapsed"))
        return next((w[0] for w in words if w[0] in "ymdhs"), "")

    return near(tokens[:at][::-1]) == "h" or near(tokens[at + 1 :]) == "s"


def _part(value: datetime, mask: str, raw: str, minutes: bool, half: bool) -> str:
    size = len(mask)
    if mask[0] == "y":
        return str(value.year) if size > 2 else f"{value.year % 100:02d}"
    if mask[0] == "m" and not minutes:
        if size >= 4:
            return MONTHS[value.month - 1]
        return _SHORT_MONTHS[value.month - 1] if size == 3 else str(value.month).zfill(size)
    if mask[0] == "d":
        if size >= 3:
            day = DAYS[value.weekday()]
            return day if size > 3 else f"{day[:3]}."
        return str(value.day).zfill(size)
    number = {"h": value.hour, "m": value.minute, "s": value.second}.get(mask[0])
    if number is None:
        return raw
    if mask[0] == "h" and half:
        number = number % 12 or 12
    return str(number).zfill(min(size, 2))


# ---------- a cell -------------------------------------------------------------------------


def _usual_day(value: datetime) -> str:
    whole = value.hour or value.minute or value.second
    return value.strftime("%d/%m/%Y %H:%M" if whole else "%d/%m/%Y")


def cell_text(value: Any, how: str | None) -> str:
    if value is None:
        return ""
    if isinstance(value, bool):
        return "VRAI" if value else "FAUX"
    how = (how or "General").strip()
    usual = how.lower() in ("general", "standard", "@", "")
    if isinstance(value, timedelta):
        moment = datetime(1900, 1, 1) + value
        return _moment(moment, "[h]:mm" if usual else how.split(";")[0], value)
    if isinstance(value, date | time):
        if isinstance(value, time):
            moment = datetime.combine(date(1900, 1, 1), value)
            return _moment(moment, "hh:mm" if usual else how.split(";")[0], None)
        moment = value if isinstance(value, datetime) else datetime.combine(value, time())
        section = _sections(how)[0]
        return (
            _usual_day(moment) if usual or not _is_date(section) else _moment(moment, section, None)
        )
    if not isinstance(value, int | float | Decimal):
        return str(value)
    if not math.isfinite(value):
        return str(value)
    if abs(float(value)) >= _HUGE:  # nobody reads three hundred zeros
        return f"{value:.6g}".upper().replace(".", ",")
    if usual:
        return plain(value)
    how = re.sub(r"(?<=[0#]) (?=[0#])", ",", how)  # « # ##0 »
    parts = _sections(how) if how.count(";") else [how]
    if value == 0 and how.count(";") >= 2:
        chosen, bare = _zero_part(how), False
        if chosen == "":
            return ""
    elif value < 0 and len(parts) > 1:
        chosen, bare = parts[1], True
    else:
        chosen, bare = parts[0], False
    if _is_date(chosen):
        return plain(value)
    if named := re.search(r"general|standard", chosen, re.IGNORECASE):  # « General" m²" »
        around = chosen[: named.start()], chosen[named.end() :]
        before, after = ("".join(p.text for p in _pieces(part)) for part in around)
        return f"{before}{plain(value)}{after}".strip()
    shown = _number(value, chosen, bare)
    return plain(value) if shown is None else shown


def _zero_part(how: str) -> str:
    """The third part of a format, that may be empty: a zero is then not shown."""
    parts = re.split(r';(?=(?:[^"]*"[^"]*")*[^"]*$)', how)
    return parts[2]
