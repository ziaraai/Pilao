"""Find words in the pages of a DCE, for the assistant (ADR-075): exact, without a model. A page
is cut in passages; the ones that hold the most of the words come first, each with its page."""

import re
from collections.abc import Iterable
from dataclasses import dataclass

from app.domain.dce import normalize

PASSAGE = 700  # characters: enough to answer, few enough to give several
SENTENCE = 400  # more of them, to finish the sentence
_DEPARTS = re.compile(r"\bderog")
_COMMON = frozenset(
    [
        "a",
        "au",
        "aux",
        "avec",
        "ce",
        "ces",
        "cette",
        "d",
        "dans",
        "de",
        "des",
        "dit",
        "du",
        "elle",
        "en",
        "est",
        "et",
        "il",
        "la",
        "le",
        "les",
        "leur",
        "ou",
        "par",
        "pas",
        "pour",
        "qu",
        "que",
        "quel",
        "quelle",
        "quels",
        "quelles",
        "qui",
        "sa",
        "se",
        "ses",
        "son",
        "sont",
        "sur",
        "un",
        "une",
        "y",
        "dce",
        "ccap",
        "cctp",
        "rc",
        "combien",
        "comment",
        "document",
        "documents",
        "marche",
        "appel",
        "offre",
        "offres",
    ]
)


@dataclass(frozen=True)
class Passage:
    file: str
    page: int
    text: str
    departs: bool = False  # « par dérogation au CCAG… »: this clause wins over the general rule


def stems(words: str) -> list[str]:
    """The words that say something, without their plural: « vitreries » finds « vitrerie »."""
    kept = [w for w in normalize(words).split() if w not in _COMMON]
    kept = kept or normalize(words).split()
    return list(dict.fromkeys(w[:-1] if len(w) > 4 and w[-1] in "sx" else w for w in kept))


def _passages(lines: list[str]) -> list[tuple[int, int]]:
    """Whole lines, together up to ``PASSAGE`` characters; one line of overlap."""
    out: list[tuple[int, int]] = []
    start = size = 0
    for n, line in enumerate(lines):
        if n > start and size + len(line) > PASSAGE:
            out.append((start, n))
            start = n - 1 if len(lines[n - 1]) < PASSAGE // 3 else n
            size = sum(map(len, lines[start:n]))
        size += len(line)
    return [*out, (start, len(lines))] if lines else out


def _cut(line: str) -> Iterable[str]:
    for start in range(0, len(line), PASSAGE):
        yield line[start : start + PASSAGE]


def _finished(lines: list[str], start: int, end: int) -> str:
    """The passage to the end of its sentence: a rule is not told without its minimum."""
    more = 0
    while end < len(lines) and not lines[end - 1].endswith((".", ";", ":", "!", "?")):
        more += len(lines[end])
        if more > SENTENCE:
            break
        end += 1
    return "\n".join(lines[start:end])


def search(pages: Iterable[tuple[str, int, str]], words: str, limit: int) -> list[Passage]:
    """The best passages of ``(file, page, text)``, a page once: with it, the one of this page
    that departs from the general rule, or that holds as many of the words. An article often
    recalls the rule of the CCAG before the clause that sets it aside: the clause comes first."""
    wanted = [re.compile(rf"\b{re.escape(s)}") for s in stems(words)]
    found = []
    for n, (file, page, text) in enumerate(pages):
        whole = normalize(text)
        if not any(p.search(whole) for p in wanted):
            continue  # most pages: not cut for nothing
        lines = [piece for raw in text.splitlines() for piece in _cut(raw.strip())]
        rows: list[tuple[int, bool, int, int, int]] = []
        for start, end in _passages(lines):
            said = normalize("\n".join(lines[start:end]))
            hits = [len(p.findall(said)) for p in wanted]
            if held := sum(1 for h in hits if h):
                departs = _DEPARTS.search(said) is not None
                rows.append((-held, not departs, -min(sum(hits), 9), start, end))
        if not rows:
            continue
        rows.sort()
        best = rows[0]
        also = [r for r in rows[1:] if not r[1]] or [r for r in rows[1:] if r[0] == best[0]]
        kept = sorted([best, *also[:1]], key=lambda r: (r[1], r[3]))
        text = "\n[…]\n".join(_finished(lines, r[3], r[4]) for r in kept)
        departs = any(not r[1] for r in kept)
        found.append((best[0], not departs, best[2], n, Passage(file, page, text, departs)))
    found.sort(key=lambda f: f[:4])
    if not found:
        return []
    enough = -found[0][0] / 2  # far fewer words than the best one: noise
    return [f[4] for f in found if -f[0] >= enough][:limit]
