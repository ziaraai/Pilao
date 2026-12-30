"""When the works take place, as the DCE says it: the lengths and the dates that the analysis
cites, in whichever rubric it put them. Given to every chapter of the memoir with their page; a
model that still asks the company for « les dates […] d'après le planning » is answered by it."""

import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import PurePosixPath
from typing import Any

from app.domain.dce import normalize

LINES = 12
SHOWN = 6  # written in the place of a question
_LENGTH = re.compile(
    r"\b\d+ (?:jours?|jrs?|j|semaines?|mois|ans?|annees?)\b|\bsemaines? \d+\b"
    r"|\b\d{1,2} \d{1,2} 20\d\d\b"
)
_WORKS = re.compile(
    r"\b(?:phases?|phasage|tranches?|zones?|planning|calendrier|chantier|travaux|livraisons?|"
    r"reception|opr|interventions?|nettoyage|preparation|achevement|demarrage)\b"
)
_ELSEWHERE = re.compile(  # lengths of something else: the bid, its payment, a penalty
    r"\b(?:penalites?|paiement|factur\w*|offres?|candidatures?|questions?|visites?|retenue|"
    r"garantie|assurances?|references?|resiliation)\b"
)
_PHASE = re.compile(r"\b(?:phases?|tranches?|zones?|livraisons?|opr)\b")
_PLANNING = re.compile(r"\b(?:planning|calendrier|phasage)\b")
_MARKER = re.compile(r"\[\s*À\s+COMPLÉTER\s*:\s*([^\]]+)\]", re.IGNORECASE)
_BY_THE_PLANNING = re.compile(
    r"\b(?:d ?apres|selon|suivant|voir|cf|conformement au|conforme au|indique\w* (?:dans|au|par))"
    r" (?:le |la |l ?)?(?:planning|calendrier|phasage)\b"
)
_WHEN = re.compile(r"\b(?:dates?|durees?|delais?|livraisons?|opr|phases?|debut|fin|jours?)\b")
AGAIN = "aux dates du planning du marché"


@dataclass(frozen=True)
class Dated:
    text: str
    file: str | None
    page: int | None
    ref: str | None = None

    @property
    def where(self) -> str:
        name = PurePosixPath(self.file).name if self.file else "DCE"
        return f"{name}, page {self.page}" if self.page else name


def _dated(text: str, item: Mapping[str, Any]) -> Dated:
    source = item.get("source") or {}
    return Dated(text, source.get("file"), source.get("page"), item.get("ref"))


def _is_when(said: str, file: str | None) -> bool:
    """A length or a date of the works: of a phase, read in the planning, or of nothing else."""
    if not _LENGTH.search(said):
        return False
    if _PHASE.search(said) or _PLANNING.search(normalize(file or "")):
        return True
    return _WORKS.search(said) is not None and not _ELSEWHERE.search(said)


def calendar(data: Mapping[str, Any]) -> list[Dated]:
    """What the analysis cites of the length and the dates of the works, each once."""
    duration = (data.get("key_info") or {}).get("duration") or {}
    found = []
    if _LENGTH.search(normalize(str(duration.get("value") or ""))):
        found.append(_dated(f"Durée : {duration['value']}", duration))
    for rubric in ("requirements", "watch_points"):
        for item in data.get(rubric) or []:
            text = " : ".join(str(item[k]).strip() for k in ("title", "text") if item.get(k))
            if _is_when(normalize(text), (item.get("source") or {}).get("file")):
                found.append(_dated(text, item))
    return list({normalize(d.text): d for d in reversed(found)}.values())[::-1][:LINES]


def with_calendar(markdown: str, dated: Sequence[Dated]) -> str:
    """The chapter where what the planning says is written, with its page, instead of asked."""
    lines = [d for d in dated if _PHASE.search(normalize(d.text))] or list(dated)
    written = False

    def told(marker: re.Match[str]) -> str:
        nonlocal written
        asked = normalize(marker[1])
        if not lines or not _BY_THE_PLANNING.search(asked) or not _WHEN.search(asked):
            return marker[0]
        if written:
            return AGAIN
        written = True
        shown = [(d.text.rstrip(" .;").replace("|", "/"), d.where) for d in lines[:SHOWN]]
        if len({where for _, where in shown}) == 1:
            said = " ; ".join(text for text, _ in shown)
            return f"selon le planning du marché ({shown[0][1]}) : {said}"
        said = " ; ".join(f"{text} ({where})" for text, where in shown)
        return f"selon le planning du marché : {said}"

    return _MARKER.sub(told, markdown)
