"""The reader who did not write the memoir (ADR-108): what the AI says of it is kept only with
the memoir's own words as a proof, and what a rule can see is found by a rule."""

import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from app.domain.memoir_checks import TO_COMPLETE, marker_key
from app.domain.memoir_plan import flatten_criteria
from app.domain.passages import Passage, passages
from app.schemas.drafting import ReviewOut

MIN_QUOTE = 12  # characters: below, any text would hold it
MIN_WORDS = 7  # a sentence shorter than that may be written twice
MAX_FINDINGS = 20
ORDER = ("contradiction", "unsupported", "repeated", "generic")
_MARKS = re.compile(r"[*_`#|]+")
_SENTENCES = re.compile(r"(?<=[.!?])\s+|\n")
_COMMITMENTS = "nos engagements"

Finding = dict[str, Any]


@dataclass(frozen=True)
class Text:
    """A chapter as it is now."""

    id: str
    title: str
    markdown: str


def flat(text: str) -> str:
    """The words, without the marks of the text."""
    return re.sub(r"\s+", " ", _MARKS.sub(" ", text)).strip().lower().strip(" «».")


def _place(quote: str, text: Text) -> tuple[int, Passage] | None:
    wanted = flat(quote)
    if len(wanted) < MIN_QUOTE:
        return None
    for n, passage in enumerate(passages(text.markdown)):
        if wanted in flat(passage.text):
            return n, passage
    return None


def _home(quote: str, texts: Sequence[Text]) -> Text | None:
    return next((t for t in texts if _place(quote, t)), None)


def grid(award_criteria: list[dict[str, Any]]) -> list[str]:
    """What the buyer scores of a memoir, with its weight when the RC gives one."""
    named = [
        f"{c.name} ({c.weight:g} %)" if c.weight is not None else c.name
        for c in flatten_criteria(award_criteria)
        if c.name.strip()
    ]
    return named or ["Valeur technique"]


# ---------- found by rules --------------------------------------------------------------------


def _table_of(passage: Passage) -> tuple[str, frozenset[str]]:
    rows = [r.strip().strip("|").split("|") for r in passage.text.split("\n")]
    first = frozenset(marker_key(r[0]) for r in rows[2:])
    return " ".join(marker_key(cell) for cell in rows[0]), first


def _repeated(section: Text, words: str, what: str, first: Text, fix: str) -> Finding:
    return {
        "kind": "repeated",
        "quotes": [{"section_id": section.id, "text": words}],
        "text": f"{what} est déjà au chapitre « {first.title} ».",
        "fix": fix,
    }


def repeats(texts: Sequence[Text]) -> list[Finding]:
    """The same table, or the same long sentence, in two chapters: the second one is too many."""
    found: list[Finding] = []
    tables: list[tuple[str, frozenset[str], Text]] = []
    sentences: dict[str, Text] = {}
    for text in texts:
        promised = False
        for passage in passages(text.markdown):
            if passage.shape in ("title", "heading"):
                promised = _COMMITMENTS in flat(passage.text)
                continue
            if passage.shape == "table":
                head, rows = _table_of(passage)
                twin = next(
                    (
                        t
                        for h, r, t in tables
                        if t.id != text.id and h == head and 2 * len(r & rows) >= len(rows) > 0
                    ),
                    None,
                )
                tables.append((head, rows, text))
                if twin:
                    fix = (
                        "Retire ce tableau et écris à sa place une phrase courte qui renvoie au "
                        f"chapitre « {twin.title} »."
                    )
                    found.append(_repeated(text, passage.text, "Ce tableau", twin, fix))
                continue
            if promised:
                continue  # that list says again what the chapter holds
            for sentence in _SENTENCES.split(TO_COMPLETE.sub("", passage.text)):
                key = marker_key(sentence)
                if len(key.split()) < MIN_WORDS:
                    continue
                first = sentences.setdefault(key, text)
                if first.id != text.id:
                    said = re.sub(r"^\s*(?:[-*•]|\d+[.)])\s+", "", sentence).strip()
                    fix = f"Retire cette phrase : elle est déjà au chapitre « {first.title} »."
                    found.append(_repeated(text, said, "Cette phrase", first, fix))
    return found


# ---------- found by the AI, checked --------------------------------------------------------------


def _scored(out: ReviewOut, texts: Sequence[Text], criteria: Sequence[str]) -> list[dict[str, Any]]:
    scores: dict[int, dict[str, Any]] = {}
    for s in out.scores:
        if not 1 <= s.criterion <= len(criteria) or s.criterion in scores:
            continue
        home = _home(s.quote, texts)
        scores[s.criterion] = {
            "criterion": criteria[s.criterion - 1],
            # a score without the words that earn it proves nothing: it is not shown
            "score": round(2 * min(10.0, max(0.0, s.score))) / 2 if home else None,
            "quote": s.quote if home else None,
            "section_id": home.id if home else None,
            "why": s.why,
            "improve": s.improve,
        }
    return [scores[n] for n in sorted(scores)]


def checked(out: ReviewOut, texts: Sequence[Text], criteria: Sequence[str]) -> dict[str, Any]:
    """What is kept of the AI's reading: each finding with its words in the memoir."""
    seen = [flat(r["quotes"][0]["text"]) for r in repeats(texts)]
    findings: list[Finding] = []
    for f in out.findings:
        quotes: list[dict[str, str]] = []
        for quote in f.quotes[:2]:
            home = _home(quote, texts)
            if home:
                quotes.append({"section_id": home.id, "text": quote})
        needed = 2 if f.kind == "contradiction" else 1
        if len(quotes) < max(needed, min(2, len(f.quotes))):
            continue
        first = flat(quotes[0]["text"])
        if needed == 2 and first == flat(quotes[1]["text"]):
            continue
        if f.kind == "repeated" and any(first in words for words in seen):
            continue  # a rule finds it already
        findings.append({"kind": f.kind, "quotes": quotes, "text": f.text, "fix": f.fix})
    return {"scores": _scored(out, texts, criteria), "findings": findings}


def to_correct(findings: Sequence[Mapping[str, Any]], texts: Sequence[Text]) -> list[Finding]:
    """What is left to correct in the memoir as it is now, what is surely wrong first: the
    findings of the AI whose words are still there, and what a rule sees. Each quote with its
    passage, the one to touch to change it."""
    by_id = {t.id: t for t in texts}
    left: list[Finding] = []
    for finding in [*findings, *repeats(texts)]:
        quotes = []
        for quote in finding["quotes"]:
            text = by_id.get(quote["section_id"])
            at = _place(quote["text"], text) if text else None
            if at:
                quotes.append({**quote, "place": at[0], "passage": at[1].text})
        if len(quotes) == len(finding["quotes"]):
            left.append({**finding, "quotes": quotes})
    left.sort(key=lambda f: ORDER.index(f["kind"]))
    return left[:MAX_FINDINGS]
