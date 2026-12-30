"""A DCE given to the model in as many calls as it needs, and their answers put together
(ADR-107): every page of every piece is read, up to ``dce_analysis_max_calls`` calls."""

import uuid
from collections.abc import Callable, Collection, Iterable, Sequence
from dataclasses import dataclass, field
from itertools import zip_longest
from typing import Any, Literal

from app.domain.dce import amends, normalize
from app.domain.lots import names_only_others
from app.schemas.dce_analysis import DceExtraction, KeyInfo, MemoirRequirements, SiteVisit, Source

SCOPE_FULL = "produis la fiche complète, toutes rubriques comprises."
SCOPE_NO_REQUIREMENTS = (
    "remplis toutes les rubriques SAUF `requirements`, que tu laisses vide (le CCTP est "
    "analysé séparément)."
)
SCOPE_NEXT = (
    "ces pages sont la suite d'un DCE trop long pour une seule lecture ({pages}) ; ses pièces "
    "principales sont lues à part. Relève ce que ces pages disent, pour toutes les rubriques"
    "{but} ; laisse vides ou nulles celles dont elles ne parlent pas, sans le signaler."
)
BUT_REQUIREMENTS = " SAUF `requirements` (le CCTP est analysé séparément)"
SCOPE_REQUIREMENTS = (
    "ne remplis QUE `requirements`, `zones` et `supports` à partir de cet extrait du CCTP "
    "({pages}), et `comment_answers` pour les commentaires que cet extrait éclaire ; laisse les autres "
    "rubriques vides ou nulles."
)


@dataclass
class Doc:
    dce_file_id: uuid.UUID
    name: str
    kind: str
    paginated: bool
    pages: list[tuple[int, str]] = field(default_factory=list)

    @property
    def size(self) -> int:
        return sum(len(t) for _, t in self.pages)

    @property
    def amends(self) -> bool:
        """It changes the other pieces: a postponement letter, a corrective notice."""
        return amends(self.name, "\n".join(t for _, t in self.pages))


def _neutralize(text: str) -> str:
    """A document must not be able to close its own <document> tag (prompt injection)."""
    return text.replace("<document", "‹document").replace("</document", "‹/document")


def render(doc: Doc, pages: list[tuple[int, str]] | None = None) -> str:
    body = []
    for number, text in pages if pages is not None else doc.pages:
        body.append(
            f"[[PAGE {number}]]\n{_neutralize(text)}" if doc.paginated else _neutralize(text)
        )
    name = doc.name.replace('"', "'")
    return f'<document name="{name}" kind="{doc.kind}">\n' + "\n".join(body) + "\n</document>"


Page = tuple[Doc, int, str]
Part = Literal["main", "next", "cctp"]
NAMED = 8  # of the pieces left out, the ones named


@dataclass(frozen=True)
class Call:
    scope: str
    documents: str
    sent: frozenset[tuple[str, int]] = frozenset()  # (file name, page) given to the model
    part: Part = "main"


def _parts_of(doc: Doc, budget: int) -> Iterable[Page]:
    """Its pages; one longer than a whole call (a Word file is one page) is cut at a line."""
    for number, text in doc.pages:
        while len(text) > budget:
            cut = text.rfind("\n", 1, budget) + 1 or budget
            yield doc, number, text[:cut]
            text = text[cut:]
        yield doc, number, text


def _windows(pages: Iterable[Page], budget: int) -> list[list[Page]]:
    """One after the other, a new call when the page does not fit any more."""
    windows: list[list[Page]] = []
    room = 0
    for page in pages:
        size = len(page[2])
        if not windows or size > room:
            windows.append([])
            room = budget
        windows[-1].append(page)
        room -= size
    return windows


def _by_doc(window: Sequence[Page]) -> list[tuple[Doc, list[tuple[int, str]]]]:
    grouped: dict[uuid.UUID, tuple[Doc, list[tuple[int, str]]]] = {}
    for doc, number, text in window:
        grouped.setdefault(doc.dce_file_id, (doc, []))[1].append((number, text))
    return [(doc, sorted(pages, key=lambda p: p[0])) for doc, pages in grouped.values()]


def _ranges(numbers: Iterable[int]) -> str:
    """« page 4 », « pages 1 à 3, 7 »."""
    runs: list[list[int]] = []
    for n in sorted(set(numbers)):
        if runs and n == runs[-1][1] + 1:
            runs[-1][1] = n
        else:
            runs.append([n, n])
    said = ", ".join(str(a) if a == b else f"{a} à {b}" for a, b in runs)
    return f"page{'s' if len(runs) > 1 or runs[0][0] != runs[0][1] else ''} {said}"


def _extract(window: Sequence[Page]) -> str:
    """« RC.pdf », pages 4 à 9 ; « Planning.docx »."""
    return " ; ".join(
        f"« {doc.name.replace('"', "'")} »"
        + (f", {_ranges(n for n, _ in pages)}" if doc.paginated else "")
        for doc, pages in _by_doc(window)
    )


def _call(window: Sequence[Page], part: Part, split: bool) -> Call:
    """``split``: the CCTP is read by other calls."""
    if part == "cctp":
        scope = SCOPE_REQUIREMENTS.format(pages=_extract(window))
    elif part == "next":
        scope = SCOPE_NEXT.format(pages=_extract(window), but=BUT_REQUIREMENTS if split else "")
    else:
        scope = SCOPE_NO_REQUIREMENTS if split else SCOPE_FULL
    documents = "\n\n".join(render(doc, pages) for doc, pages in _by_doc(window))
    return Call(scope, documents, frozenset((doc.name, n) for doc, n, _ in window), part)


def plan_calls(
    docs: list[Doc],
    budget: int,
    max_calls: int,
    near: Collection[tuple[str, int]] = (),
    lots: str | None = None,
) -> tuple[list[Call], list[str]]:
    """One call if everything fits; otherwise the RC, the CCAP and the other pieces, in as many
    calls as needed, and the CCTPs apart.

    When even ``max_calls`` do not suffice: ``near``, the (file, page) pairs the company's
    comments speak of, come first (ADR-074), and the pieces of the lots it does not answer
    (``lots``: its choice) come last. What was not read is said."""
    if sum(d.size for d in docs) <= budget:
        whole = [(d, n, t) for d in docs for n, t in d.pages]
        return ([_call(whole, "main", split=False)] if whole else []), []

    docs = sorted(docs, key=lambda d: names_only_others(lots, d.name.rsplit("/", 1)[-1]))
    general = [p for d in docs if d.kind != "cctp" for p in _parts_of(d, budget)]
    cctp = [p for d in docs if d.kind == "cctp" for p in _parts_of(d, budget)]
    main, slices = _windows(general, budget), _windows(cctp, budget)
    if len(main) + len(slices) > max_calls and near:

        def later(page: Page) -> bool:
            return (page[0].name, page[1]) not in near and not page[0].amends

        main = _windows(sorted(general, key=later), budget)
        slices = _windows(sorted(cctp, key=later), budget)
    split = bool(slices)
    calls = [_call(w, "next" if n else "main", split) for n, w in enumerate(main)]
    apart = [_call(w, "cctp", split) for w in slices]
    if len(main) + len(slices) <= max_calls:
        return calls + apart, []
    # one of each in turn: neither the CCTP nor the other pieces are forgotten
    turns = [w for pair in zip_longest(slices, main[1:]) for w in pair if w is not None]
    kept = turns[: max_calls - len(main[:1])]
    left = turns[len(kept) :]
    own = {id(w) for w in main[:1] + kept}
    asked = [c for c, w in zip(calls + apart, main + slices, strict=True) if id(w) in own]
    return asked, _left_out(main[:1] + kept, left)


def _left_out(kept: Sequence[Sequence[Page]], left: Sequence[Sequence[Page]]) -> list[str]:
    """What nobody read, said to the company: whole pieces, then parts of others."""
    begun = {p[0].dce_file_id for w in kept for p in w}
    unread, partly = [], []
    for doc, pages in _by_doc([p for w in left for p in w]):
        name = f"« {doc.name.rsplit('/', 1)[-1]} »"
        if doc.dce_file_id not in begun:
            unread.append(name)
            continue
        read = {n for w in kept for d, n, _ in w if d is doc}
        missing = [n for n, _ in pages if n not in read] if doc.paginated else []
        if missing:
            which = _ranges(missing)
            name += f" (sans {'les' if which.startswith('pages') else 'la'} {which})"
        partly.append(name)
    said = []
    for label, names in (("pas lus", unread), ("lu en partie", partly)):
        if names:
            more = len(names) - NAMED
            others = (
                f" et {more} autre{'s' * (more > 1)} pièce{'s' * (more > 1)}" if more > 0 else ""
            )
            said.append(f"DCE très volumineux, {label} : {', '.join(names[:NAMED])}{others}.")
    return said


# ---------- the answers put together ------------------------------------------------------

Resolve = Callable[[Source | None], dict[str, Any] | None]
_SOURCED = [name for name in KeyInfo.model_fields if name not in ("lots", "framework_amounts")]


def merge(answered: Sequence[tuple[Call, DceExtraction]], resolve: Resolve) -> DceExtraction:
    """One sheet: the first part (the RC, what changes it) keeps what it proves with a page, the
    next ones complete it. The lists add up, without what is said twice."""
    general = [r for c, r in answered if c.part != "cctp"]
    out = general[0].model_copy(deep=True) if general else DceExtraction()
    for later in general[1:]:
        _complete(out, later, resolve)
    apart = [r for c, r in answered if c.part == "cctp"]
    out.requirements += [q for r in apart for q in r.requirements]
    for r in apart:
        _site(out, r)
    return out


def _site(out: DceExtraction, later: DceExtraction) -> None:
    """The zones and the materials of another part; one said twice is kept once, unless its
    dates differ: a zone is sometimes handed over in two steps."""
    for zone in later.zones:
        same = [z for z in out.zones if normalize(z.name) == normalize(zone.name)]
        if all(z.start and zone.start and z.start != zone.start for z in same):
            out.zones.append(zone)
    known = {normalize(s.name) for s in out.supports}
    for support in later.supports:
        if normalize(support.name) not in known:
            known.add(normalize(support.name))
            out.supports.append(support)


def _complete(out: DceExtraction, later: DceExtraction, resolve: Resolve) -> None:
    def proven(item: Any, *values: Any) -> bool:
        said = any(v not in (None, "", []) for v in values)
        return item is not None and said and resolve(item.source) is not None

    for name in _SOURCED:
        mine, theirs = getattr(out.key_info, name), getattr(later.key_info, name)
        if not proven(mine, mine and mine.value) and proven(theirs, theirs and theirs.value):
            setattr(out.key_info, name, theirs)
    mine, theirs = out.questions_deadline, later.questions_deadline
    if not proven(mine, mine and mine.value) and proven(theirs, theirs and theirs.value):
        out.questions_deadline = theirs

    def bounds(info: KeyInfo) -> bool:
        amounts = info.framework_amounts
        return amounts is not None and proven(
            amounts, amounts.minimum_eur_ht, amounts.maximum_eur_ht
        )

    if not bounds(out.key_info) and bounds(later.key_info):
        out.key_info.framework_amounts = later.key_info.framework_amounts

    def visited(visit: SiteVisit) -> bool:
        return proven(visit, visit.mandatory, visit.dates, visit.details)

    if not visited(out.site_visit) and visited(later.site_visit):
        out.site_visit = later.site_visit
    _memoir(out, later.memoir_requirements, proven)

    # said once in a DCE: the lists of two parts are never mixed
    if not any(proven(lot, lot.title) for lot in out.key_info.lots):
        out.key_info.lots = later.key_info.lots or out.key_info.lots
    if not any(proven(c, c.name) for c in out.award_criteria):
        out.award_criteria = later.award_criteria or out.award_criteria

    papers = {normalize(d.name) for d in out.required_documents}
    out.required_documents += [
        d for d in later.required_documents if normalize(d.name) not in papers
    ]
    points = {normalize(w.text) for w in out.watch_points}
    out.watch_points += [w for w in later.watch_points if normalize(w.text) not in points]
    out.requirements += later.requirements
    _site(out, later)


def _memoir(out: DceExtraction, found: MemoirRequirements, proven: Callable[..., bool]) -> None:
    """The RC says « 20 pages », the frame given further says the chapters: both are kept, with
    the page of the chapters."""
    rules = out.memoir_requirements

    def says(m: MemoirRequirements) -> bool:
        given = m.imposed_outline, m.max_pages, m.format_constraints, m.response_template_provided
        return proven(m, *given)

    if not says(found):
        return
    if not says(rules):
        out.memoir_requirements = found
    elif found.imposed_outline and not rules.imposed_outline:
        out.memoir_requirements = found.model_copy(
            update={
                "max_pages": rules.max_pages or found.max_pages,
                "format_constraints": rules.format_constraints or found.format_constraints,
                "response_template_provided": bool(
                    rules.response_template_provided or found.response_template_provided
                ),
            }
        )
