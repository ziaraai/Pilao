"""How many people the company employs (ADR-107): one total, given once. The lines of the team
are added only when nothing makes them doubtful; Pilao never chooses between two figures."""

import re
from collections.abc import Iterable, Sequence
from dataclasses import dataclass

from app.domain.crm import normalize_name

# The register's ranges (INSEE, « tranche d'effectif salarié »): from, to (None: no limit).
_RANGES: dict[str, tuple[int, int | None]] = {
    "00": (0, 0),
    "01": (1, 2),
    "02": (3, 5),
    "03": (6, 9),
    "11": (10, 19),
    "12": (20, 49),
    "21": (50, 99),
    "22": (100, 199),
    "31": (200, 249),
    "32": (250, 499),
    "41": (500, 999),
    "42": (1000, 1999),
    "51": (2000, 4999),
    "52": (5000, 9999),
    "53": (10000, None),
}

# Words that say the same trade, or say nothing of it, and the level of the agreement.
_CLEANING = {"proprete", "service", "entretien", "nettoyage", "menage"}
_EMPTY = {"de", "d", "du", "des", "la", "le", "les", "l", "e", "s", "h", "f", "hf"}
_LEVEL = re.compile(
    r"\b(?:(?:as|aqs|atqs|ce|mp|cl)\s?\d(?:\s?[a-c]\b)?"
    r"|(?:niveau|echelon|coefficient|coef)\s?\w+)\b"
)


@dataclass(frozen=True)
class TeamLine:
    key: str
    name: str
    count: int
    from_crm: bool = False  # its agents are counted one by one in the CRM
    apart: bool = False  # « ce sont d'autres personnes », said by the company


@dataclass(frozen=True)
class Team:
    lines: Sequence[TeamLine]
    total: int | None  # given by the company
    code: str | None  # the register's range

    @property
    def counted(self) -> int:
        return sum(line.count for line in self.lines)


def _figure(n: int) -> str:
    return f"{n:,}".replace(",", " ")


def people(n: int) -> str:
    return f"{_figure(n)} personne{'s' if n > 1 else ''}"


def range_text(code: str | None) -> str | None:
    """« 11 » → « 10 à 19 salariés »; None when the register says nothing we can read."""
    if code not in _RANGES:
        return None
    low, high = _RANGES[code]
    if high is None:
        return f"{_figure(low)} salariés et plus"
    if high == 0:
        return "aucun salarié"
    return f"{_figure(low)} {'ou' if high - low == 1 else 'à'} {_figure(high)} salariés"


def fits(total: int, code: str | None) -> bool:
    """True when the register does not say otherwise."""
    if code not in _RANGES:
        return True
    low, high = _RANGES[code]
    return low <= total and (high is None or total <= high)


def _trade_and_level(name: str) -> tuple[str, str]:
    plain = normalize_name(name)
    level = " ".join(re.sub(r"\s", "", m) for m in _LEVEL.findall(plain))
    words = [
        w[:-1] if len(w) > 3 and w[-1] == "s" else w
        for w in _LEVEL.sub(" ", plain).split()
        if w not in _EMPTY
    ]
    if words[:1] == ["agent"]:
        words = ["agent", *("proprete" if w in _CLEANING else w for w in words[1:])]
    return " ".join(dict.fromkeys(words)), level


def _maybe_same(one: TeamLine, other: TeamLine) -> bool:
    if (one.from_crm and other.from_crm) or (one.apart and other.apart):
        return False
    trade, level = _trade_and_level(one.name)
    trade2, level2 = _trade_and_level(other.name)
    return bool(trade) and trade == trade2 and (not level or not level2 or level == level2)


def alike(lines: Iterable[TeamLine]) -> list[list[TeamLine]]:
    """The lines that may count the same people twice, in the order they were given."""
    given = list(lines)
    groups: list[list[int]] = []
    for i, line in enumerate(given):
        near = [g for g in groups if any(_maybe_same(line, given[j]) for j in g)]
        groups = [g for g in groups if g not in near] + [sorted([i, *(j for g in near for j in g)])]
    return [[given[i] for i in g] for g in sorted(groups) if len(g) > 1]


def kept(group: Sequence[TeamLine]) -> list[TeamLine]:
    """What stays when a group counts the same people: the CRM's own lines, else the largest."""
    crm = [line for line in group if line.from_crm]
    return crm or [max(group, key=lambda line: line.count)]


def doubtful(team: Team) -> bool:
    """No total given, and the lines do not make one: only the company can say it."""
    if team.total is not None or not team.lines:
        return False
    return bool(alike(team.lines)) or not fits(team.counted, team.code)


def notice(team: Team) -> str | None:
    """What does not add up, with the figures; None when all is well."""
    known, counted = range_text(team.code), people(team.counted)
    if team.total is not None:
        if team.counted > team.total:
            return (
                f"Vos lignes comptent {counted}, plus que l'effectif total ({_figure(team.total)}). "
                "Corrigez les lignes : elles vont dans vos dossiers."
            )
        if not fits(team.total, team.code):
            return (
                f"Le registre officiel (INSEE) indique {known}, vous dites {_figure(team.total)}. Il peut "
                "avoir du retard : gardez votre chiffre s'il est juste."
            )
        return None
    if not doubtful(team):
        return None
    if not fits(team.counted, team.code):
        return (
            f"Vos lignes comptent {counted}, le registre officiel (INSEE) indique {known}. "
            "Donnez l'effectif total : c'est lui qui ira dans vos documents."
        )
    return (
        f"Vos lignes comptent {counted}, peut-être deux fois les mêmes. "
        "Donnez l'effectif total : c'est lui qui ira dans vos documents."
    )
