"""Find words in the pages of a DCE, for the assistant (ADR-075): exact, without a model. A page
is cut in passages; the ones that hold the most of the words come first, each with its page."""

import re
from collections.abc import Iterable
from dataclasses import dataclass

from app.domain.dce import normalize

PASSAGE = 700  # characters: enough to answer, few enough to give several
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


def stems(words: str) -> list[str]:
    """The words that say something, without their plural: « vitreries » finds « vitrerie »."""
    kept = [w for w in normalize(words).split() if w not in _COMMON]
    kept = kept or normalize(words).split()
    return list(dict.fromkeys(w[:-1] if len(w) > 4 and w[-1] in "sx" else w for w in kept))


def _passages(text: str) -> list[str]:
    """Whole lines, together up to ``PASSAGE`` characters; one line of overlap."""
    out: list[str] = []
    lines: list[str] = []
    for line in (piece for raw in text.splitlines() for piece in _cut(raw.strip())):
        if lines and sum(map(len, lines)) + len(line) > PASSAGE:
            out.append("\n".join(lines))
            lines = lines[-1:] if len(lines[-1]) < PASSAGE // 3 else []
        lines.append(line)
    return [*out, "\n".join(lines)] if lines else out


def _cut(line: str) -> Iterable[str]:
    for start in range(0, len(line), PASSAGE):
        yield line[start : start + PASSAGE]


def search(pages: Iterable[tuple[str, int, str]], words: str, limit: int) -> list[Passage]:
    """The best passages of ``(file, page, text)``, one a page at most."""
    wanted = [(s, re.compile(rf"\b{re.escape(s)}")) for s in stems(words)]
    found = []
    for n, (file, page, text) in enumerate(pages):
        whole = normalize(text)
        if not any(p.search(whole) for _, p in wanted):
            continue  # most pages: not cut for nothing
        best: tuple[int, int, str] | None = None
        for passage in _passages(text):
            said = normalize(passage)
            hits = [len(p.findall(said)) for _, p in wanted]
            held = sum(1 for h in hits if h)
            if held and (best is None or (held, min(sum(hits), 9)) > best[:2]):
                best = (held, min(sum(hits), 9), passage)
        if best is not None:
            found.append((-best[0], -best[1], n, Passage(file, page, best[2])))
    found.sort(key=lambda f: f[:3])
    if not found:
        return []
    enough = -found[0][0] / 2  # far fewer words than the best one: noise
    return [f[3] for f in found if -f[0] >= enough][:limit]
