"""Deterministic guards on generated chapters (docs/08 §4, CLAUDE.md §5.1).

The model must not invent company data. Whatever it writes, the text goes through:
* the chapter title forced to the planned (possibly imposed) title;
* `[À COMPLÉTER : …]` markers collected;
* commitments detected ("nous garantissons", "sous 2 heures"…) for the user to validate;
* every number and every proper noun checked against the data the model was given: one that
  appears in none of the inputs is flagged — that is where invented facts usually hide.

Each flag carries the ``term`` to highlight in the text (US-4.4 CA3).
"""

import re
import unicodedata
from dataclasses import dataclass

from app.domain.tender_words import (
    ELISION,
    NUMBER,
    WORD,
    TenderWords,
    measures_of,
    norm_number,
    words_of,
)

TO_COMPLETE = re.compile(r"\[\s*À\s+COMPLÉTER\s*:\s*([^\]]+)\]", re.IGNORECASE)
_COMMITMENT_PATTERNS = (
    r"nous (nous )?engageons",
    r"nous garantissons",
    r"garanti[es]? ",
    r"sans d[ée]lai",
    r"sous \d+\s*(h|heures?|min|minutes?|jours?)",
    r"dans un d[ée]lai de \d+",
    r"24\s*h\s*/\s*24",
    r"7\s*j\s*/\s*7",
    r"z[ée]ro (d[ée]faut|r[ée]clamation)",
    r"100\s*%",
)
_ABSENT = " — absent de vos données : "  # then the sentence
_IGNORED_NUMBERS = {"1", "2", "3", "4", "5", "6", "7", "8", "9", "10"}  # list markers, ordinals...
_HEADING = re.compile(r"^\s*#{1,6}\s")
_TABLE_RULE = re.compile(r"^\s*\|?\s*:?-{3,}")
_LIST_MARKER = re.compile(r"^\s*(?:[-*•]|\d+[.)])\s+")
# Capitalized by French administrative style, or generic sector acronyms: not names to check.
_GENERIC_WORDS = frozenset(
    [
        "acheteur",
        "titulaire",
        "marché",
        "marchés",
        "pouvoir",
        "adjudicateur",
        "maître",
        "maîtrise",
        "ouvrage",
        "œuvre",
        "état",
        "république",
        "client",
        "clients",
        "entreprise",
        "société",
        "direction",
        "responsable",
        "chef",
        "équipe",
        "agent",
        "agents",
        "prestataire",
        "annexe",
        "article",
        "chapitre",
        "lot",
        "lots",
        "mairie",
        "ville",
        "département",
        "région",
        "commune",
        "service",
        "services",
        "france",
        "français",
        "française",
        "europe",
        "européen",
        "européenne",
        "nous",
        "notre",
        "nos",
        "vous",
        "votre",
        "vos",
    ]
)
_GENERIC_ACRONYMS = frozenset(
    [
        "CCTP",
        "CCAP",
        "RC",
        "BPU",
        "DPGF",
        "DQE",
        "DCE",
        "AE",
        "PME",
        "TPE",
        "ETI",
        "HT",
        "TTC",
        "TVA",
        "EPI",
        "ISO",
        "QSE",
        "RSE",
        "CSE",
        "SST",
        "FDS",
        "CACES",
        "HACCP",
        "BTP",
        "VMC",
        "PMR",
        "ERP",
        "IGH",
        "SSIAP",
        "UV",
        "COV",
        "PSE",
        "DOE",
        "DUERP",
        "PPSPS",
        "PGC",
        "SIRET",
        "SIREN",
        "NAF",
        "URSSAF",
        "KBIS",
        "DC1",
        "DC2",
        "DUME",
    ]
)


@dataclass(frozen=True)
class Flag:
    type: str  # to_complete | commitment | number | name | length
    text: str
    term: str | None = None  # what to highlight in the chapter
    kind: str | None = None  # to_complete: the profile drawer it belongs to (app.domain.missing)


def marker_key(text: str) -> str:
    """Two spellings of the same missing item share a key (« Nombre d’agents » = « nombre
    d'agents ») : no accents, lower case, punctuation as spaces, spaces squeezed."""
    plain = unicodedata.normalize("NFKD", text)
    plain = "".join(c for c in plain if not unicodedata.combining(c)).lower()
    return " ".join(re.sub(r"[^\w]+", " ", plain).split())


def flag_dicts(flags: list[Flag]) -> list[dict[str, object]]:
    """How a chapter's flags are stored (``memoir_sections.flags``)."""
    return [{"type": f.type, "text": f.text, "term": f.term, "kind": f.kind} for f in flags]


def numbers_in(text: str) -> set[str]:
    return {norm_number(m.group(1)) for m in NUMBER.finditer(text)}


def force_title(markdown: str, title: str) -> str:
    """The chapter starts with exactly ``## <planned title>`` (an imposed title is kept)."""
    body = markdown.strip()
    lines = body.split("\n")
    if lines and lines[0].lstrip().startswith("#"):
        lines = lines[1:]
    return f"## {title}\n\n" + "\n".join(lines).strip()


def _segments(markdown: str) -> list[str]:
    """Sentences, list items and table cells: the places where a capital letter is expected.
    Titles are left out (they come from the plan)."""
    out: list[str] = []
    for raw in markdown.split("\n"):
        line = raw.strip()
        if not line or _HEADING.match(line) or _TABLE_RULE.match(line):
            continue
        cells = line.strip("|").split("|") if line.startswith("|") else [line]
        for cell in cells:
            cell = _LIST_MARKER.sub("", cell)
            out += [x.strip() for x in re.split(r"(?<=[.!?])\s+", cell) if x.strip()]
    return out


def count_words(markdown: str) -> int:
    return len(re.findall(r"\w+", TO_COMPLETE.sub("", markdown)))


def _known(word: str, known: set[str]) -> bool:
    """« sud-ouest » is known when the DCE writes « Sud Ouest »."""
    return word in known or ("-" in word and all(p in known for p in word.split("-")))


def _names(segment: str, known: set[str]) -> list[str]:
    """Capitalized words that do not start the segment, grouped ("Jean Dupont"), unknown."""
    groups: list[list[str]] = []
    previous_end = None
    for i, m in enumerate(WORD.finditer(segment)):
        word = ELISION.sub("", m.group())
        before = segment[: m.start()].rstrip()
        starts = i == 0 or before[-1:] in ":«(“\"'"
        capital = word[:1].isupper() and len(word) > 1 and not starts
        if not capital:
            previous_end = None
            continue
        if previous_end is not None and segment[previous_end : m.start()].isspace():
            groups[-1].append(word)
        else:
            groups.append([word])
        previous_end = m.end()
    names = []
    for group in groups:
        unknown = [
            w
            for w in group
            if not _known(w.lower(), known)
            and w.lower() not in _GENERIC_WORDS
            and w.upper() not in _GENERIC_ACRONYMS
        ]
        if unknown:
            names.append(" ".join(group))
    return names


def _commitments(markdown: str, model_commitments: list[str]) -> list[Flag]:
    found: dict[str, str | None] = {}
    for segment in _segments(markdown):
        plain = unicodedata.normalize("NFC", segment.lower())
        if any(re.search(p, plain) for p in _COMMITMENT_PATTERNS):
            found[segment] = segment
    for c in model_commitments:
        c = c.strip()
        if c and c not in found:
            found[c] = c if c in markdown else None
    return [Flag("commitment", c[:300], term) for c, term in found.items()]


def _to_complete(markdown: str) -> list[Flag]:
    return [Flag("to_complete", m.group(1).strip()) for m in TO_COMPLETE.finditer(markdown)]


def _length(markdown: str, word_budget: int) -> list[Flag]:
    words = count_words(markdown)
    if word_budget and words > word_budget * 1.3:
        return [Flag("length", f"{words} mots pour un budget de {word_budget} : à raccourcir.")]
    return []


def check_chapter(
    markdown: str,
    context: str,
    model_commitments: list[str],
    word_budget: int,
    tender: str = "",
) -> list[Flag]:
    """``context``: what the company and the analysis say. ``tender``: the whole DCE, whose
    names are known, and its figures for what they count (« 36 mois », never « 36 agents »)."""
    flags = _to_complete(markdown) + _commitments(markdown, model_commitments)
    dce = TenderWords(tender)
    known_numbers, known_words = numbers_in(context), words_of(context) | dce.words
    seen: set[tuple[str, str]] = set()
    for segment in _segments(TO_COMPLETE.sub("", markdown)):
        undated = dce.without_dates(segment)
        for m in NUMBER.finditer(undated):
            raw = m.group(1)
            number = norm_number(raw)
            if number in known_numbers or number in _IGNORED_NUMBERS or ("n", raw) in seen:
                continue
            if dce.says(undated, m):
                continue
            seen.add(("n", raw))
            flags.append(Flag("number", f"{raw}{_ABSENT}{segment[:200]}", raw))
        for name in _names(segment, known_words):
            if ("w", name) not in seen:
                seen.add(("w", name))
                flags.append(Flag("name", f"{name}{_ABSENT}{segment[:200]}", name))
    return flags + _length(markdown, word_budget)


def same_doubt(one: dict[str, object], other: dict[str, object]) -> bool:
    """The same name; the same figure when it counts the same thing, « 36 mois » twice."""
    if one["type"] != other["type"] or one["type"] not in ("number", "name"):
        return False
    a, b = str(one.get("term") or ""), str(other.get("term") or "")
    if one["type"] == "name":
        return a.casefold() == b.casefold()
    if norm_number(a) != norm_number(b):
        return False
    first, second = (str(f["text"]).partition(_ABSENT)[2] for f in (one, other))
    return first == second or bool(measures_of(first, a) & measures_of(second, b))


def asked_once(chapters: list[list[dict[str, object]]]) -> list[list[dict[str, object]]]:
    """The flags of each chapter, a same figure or name asked in the first one that holds it."""
    asked: list[dict[str, object]] = []
    out = []
    for flags in chapters:
        out.append([f for f in flags if not any(same_doubt(f, a) for a in asked)])
        asked += [f for f in out[-1] if f["type"] in ("number", "name")]
    return out


def flags_after_edit(
    markdown: str, previous: list[dict[str, object]], word_budget: int
) -> list[Flag]:
    """The user's own words are not "invented": markers, commitments and length are recomputed;
    a number or a name the model had invented stays flagged while it is still in the text."""
    text = TO_COMPLETE.sub("", markdown)
    drawers = {
        marker_key(str(f["text"])): str(f["kind"])
        for f in previous
        if f.get("type") == "to_complete" and f.get("kind") and f.get("text")
    }
    todos = [
        Flag(f.type, f.text, f.term, drawers.get(marker_key(f.text)))
        for f in _to_complete(markdown)
    ]
    kept = [
        Flag(str(f["type"]), str(f["text"]), str(f["term"]))
        for f in previous
        if f.get("type") in ("number", "name") and f.get("term") and str(f["term"]) in text
    ]
    return todos + _commitments(markdown, []) + kept + _length(markdown, word_budget)
