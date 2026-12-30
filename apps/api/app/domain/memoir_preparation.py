"""What is settled once before a memoir is written (ADR-108): rules only, no AI here.

A good memoir comes from crossing the documents of the tender before writing. The AI receives
the facts of the DCE, numbered, each with its page; it answers with their numbers, so what it
crosses is always something the DCE says. Pilao then checks its answer: a commitment never holds
a figure nobody gave, each belongs to one chapter, and each table has one chapter only."""

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from app.domain.dce import normalize
from app.domain.memoir_checks import TO_COMPLETE, check_chapter, marker_key
from app.domain.promises import Promise, already_promised, measures
from app.domain.zone_planning import day, square_metres
from app.schemas.drafting import PreparationOut

Prepared = dict[str, Any]  # as stored in ``memoirs.preparation``

MAX_FACTS, FACT_CHARS = 260, 400
MAX_CROSSINGS, MAX_COMMITMENTS, MAX_MESSAGES = 12, 10, 6

TABLES: dict[str, tuple[str, tuple[str, ...]]] = {
    # what a memoir shows once -> its name, and the words of the chapter it belongs to
    "team": ("équipe", ("humain", "equipe", "personnel", "effectif", "encadrement", "moyens")),
    "references": ("références", ("reference", "experience")),
    "equipment": ("matériel", ("materiel", "equipement", "moyens")),
    "products": ("produits", ("produit", "materiel", "moyens")),
    "planning": ("planning", ("planning", "phasage", "calendrier", "delai", "organisation")),
    "controls": ("contrôles", ("controle", "qualite", "suivi")),
}
_OWN_TABLE = {"team": "équipe de ce chantier (colonnes Poste, Nombre, Rôle sur ce chantier)"}
_SAID = {"title": "Objet", "duration": "Durée", "submission_deadline": "Date limite de remise"}


@dataclass(frozen=True)
class Chapter:
    id: str
    title: str


@dataclass(frozen=True)
class Fact:
    ref: str
    text: str
    file: str | None = None
    page: int | None = None

    @property
    def line(self) -> str:
        page = f" p. {self.page}" if self.page else ""
        return f"[{self.ref}] {self.text}" + (f" ({self.file}{page})" if self.file else "")


# ---------- what the DCE says ------------------------------------------------------------------


def _dates(zone: Mapping[str, Any]) -> str:
    start, end = day(zone.get("start")), day(zone.get("end"))
    if start and end:
        return f"du {start:%d/%m/%Y} au {end:%d/%m/%Y}"
    if start or end:
        return f"à partir du {start:%d/%m/%Y}" if start else f"jusqu'au {end:%d/%m/%Y}"
    return ""


def zone_line(zone: Mapping[str, Any]) -> str:
    surface = zone.get("surface_m2")
    parts = [
        _dates(zone),
        zone.get("when"),
        square_metres(surface) if surface else None,
        zone.get("access"),
        zone.get("constraint"),
    ]
    return f"Zone « {zone.get('name')} » : " + (", ".join(p for p in parts if p) or "sans détail")


def support_line(support: Mapping[str, Any]) -> str:
    said = [
        ("", support.get("where")),
        ("entretien : ", support.get("method")),
        ("produit : ", support.get("product")),
        ("interdit : ", support.get("forbidden")),
    ]
    detail = ", ".join(f"{label}{value}" for label, value in said if value)
    return f"Support « {support.get('name')} »" + (f" : {detail}" if detail else "")


def _criterion(criterion: Mapping[str, Any]) -> str:
    def weighed(c: Mapping[str, Any]) -> str:
        weight = c.get("weight_pct")
        return str(c.get("name")) + (f" ({weight:g} %)" if weight is not None else "")

    parts = ", ".join(weighed(s) for s in criterion.get("subcriteria") or [])
    return f"Critère de notation : {weighed(criterion)}" + (f" : {parts}" if parts else "")


def facts_of(
    data: Mapping[str, Any],
    requirements: Iterable[tuple[str, str | None, int | None]],
    prices: Iterable[str],
) -> list[Fact]:
    """The facts the AI crosses: the sheet of the analysis, the requirements with their page,
    the lines of the buyer's price file (never a price)."""
    found: list[tuple[str, str | None, int | None]] = []

    def add(text: object, source: Any) -> None:
        if text:
            source = source if isinstance(source, dict) else {}
            found.append((str(text), source.get("file"), source.get("page")))

    key_info = data.get("key_info") or {}
    for key, label in _SAID.items():
        point = key_info.get(key) or {}
        if point.get("value"):
            add(f"{label} : {point['value']}", point.get("source"))
    questions, visit = data.get("questions_deadline") or {}, data.get("site_visit") or {}
    if questions.get("value"):
        add(f"Date limite des questions : {questions['value']}", questions.get("source"))
    if visit.get("dates") or visit.get("details"):
        said = " ".join([*(visit.get("dates") or []), visit.get("details") or ""])
        add(f"Visite du site : {said}".strip(), visit.get("source"))
    for criterion in data.get("award_criteria") or []:
        add(_criterion(criterion), criterion.get("source"))
    asked = data.get("memoir_requirements") or {}
    if asked.get("format_constraints"):
        add(f"Forme du mémoire : {asked['format_constraints']}", asked.get("source"))
    for zone in data.get("zones") or []:
        add(zone_line(zone), zone.get("source"))
    for support in data.get("supports") or []:
        add(support_line(support), support.get("source"))
    found += [(text, file, page) for text, file, page in requirements if text]
    for point in data.get("watch_points") or []:
        add(point.get("text"), point.get("source"))
    found += [(f"Ligne du fichier de prix : {line}", None, None) for line in prices if line]
    return [
        Fact(f"F{n}", " ".join(text.split())[:FACT_CHARS], file, page)
        for n, (text, file, page) in enumerate(found[:MAX_FACTS], start=1)
    ]


# ---------- what the AI settled, checked --------------------------------------------------------


def place_tables(
    chapters: Sequence[Chapter], said: Mapping[str, int], held: Iterable[str]
) -> dict[str, str]:
    """Each table the company can fill has one chapter: the one the AI chose, else the one whose
    title speaks of it, else the first."""
    placed: dict[str, str] = {}
    titles = [normalize(c.title) for c in chapters]
    for key in [k for k in TABLES if k in set(held)]:
        number = said.get(key)
        if number is not None and 1 <= number <= len(chapters):
            placed[key] = chapters[number - 1].id
            continue
        hints = TABLES[key][1]
        spoken = (n for hint in hints for n, title in enumerate(titles) if hint in title)
        if chapters:
            placed[key] = chapters[next(spoken, 0)].id
    return placed


def _known(text: str, company: str, tender: str) -> bool:
    """Every figure of a commitment comes from the company or from the DCE."""
    figures = measures(TO_COMPLETE.sub("", text))
    if not figures <= measures(company) | measures(tender):
        return False
    return not any(f.type == "number" for f in check_chapter(text, company, [], 0, tender))


def _state(text: str, held: Sequence[Promise]) -> str:
    if TO_COMPLETE.search(text):
        return "to_complete"
    return "held" if already_promised(text, held) else "to_confirm"


def checked(
    out: PreparationOut,
    facts: Sequence[Fact],
    chapters: Sequence[Chapter],
    company: str,
    tender: str,
    held: Sequence[Promise],
    tables: Iterable[str],
) -> Prepared:
    """What is kept of the AI's answer. ``company``: what the company said of itself and of this
    market; ``held``: the promises it already accepted; ``tables``: those it can fill."""
    by_ref = {f.ref: f for f in facts}

    def chapter(number: int | None) -> str | None:
        inside = number is not None and 1 <= number <= len(chapters)
        return chapters[number - 1].id if number is not None and inside else None

    crossings = []
    for c in out.crossings:
        refs = list(dict.fromkeys(c.facts))
        enough = len(refs) >= (2 if c.kind == "contradiction" else 1)
        if not enough or any(r not in by_ref for r in refs):
            continue
        crossings.append(
            {
                "subject": c.subject,
                "kind": c.kind,
                "facts": [
                    {"text": f.text, "file": f.file, "page": f.page}
                    for f in (by_ref[r] for r in refs[:3])
                ],
                "consequence": c.consequence,
                "action": c.action,
                "text": c.text,
                "chapter": chapter(c.chapter),
            }
        )
    commitments: dict[str, dict[str, Any]] = {}
    for p in out.commitments:
        key, home = marker_key(p.text), chapter(p.chapter)
        if home is None or key in commitments or not _known(p.text, company, tender):
            continue
        commitments[key] = {
            "text": p.text,
            "check": p.check,
            "state": _state(p.text, held),
            "chapter": home,
        }
    return {
        "guiding_line": out.guiding_line,
        "key_messages": out.key_messages[:MAX_MESSAGES],
        "avoid": out.avoid[:MAX_MESSAGES],
        "crossings": crossings[:MAX_CROSSINGS],
        "commitments": list(commitments.values())[:MAX_COMMITMENTS],
        "angles": {home: a.angle for a in out.chapters if (home := chapter(a.chapter))},
        "tables": place_tables(chapters, out.tables, tables),
    }


# ---------- what each chapter is told -----------------------------------------------------------


def _listed(title: str, lines: Iterable[str]) -> str:
    kept = [f"- {line}" for line in lines]
    return "\n".join([f"{title} :", *kept]) if kept else ""


def _source(fact: Mapping[str, Any]) -> str:
    page = f" p. {fact['page']}" if fact.get("page") else ""
    return f"« {fact['text']} »" + (f" ({fact['file']}{page})" if fact.get("file") else "")


def told(prepared: Prepared | None, chapters: Sequence[Chapter], chapter_id: str) -> str:
    """What one chapter is given of the preparation: the line of the whole memoir, its own part,
    and what the other chapters say already."""
    if not prepared:
        return "(aucune préparation)"
    title = {c.id: c.title for c in chapters}
    own = [c for c in prepared["commitments"] if c["chapter"] == chapter_id]
    others = [c for c in prepared["commitments"] if c["chapter"] != chapter_id]
    say = [c for c in prepared["crossings"] if c["action"] == "say"]
    tables = prepared["tables"]
    blocks = [
        f"Ligne directrice : {prepared['guiding_line']}" if prepared["guiding_line"] else "",
        _listed("Messages clés de tout le mémoire", prepared["key_messages"]),
        _listed("À ne pas écrire", prepared["avoid"]),
        f"Angle de ce chapitre : {angle}" if (angle := prepared["angles"].get(chapter_id)) else "",
        _listed(
            "Points des pièces à traiter ici",
            (
                f"{c['subject']} : {' / '.join(map(_source, c['facts']))}. {c['consequence']} "
                f"À écrire : {c['text']}"
                for c in say
                if c["chapter"] == chapter_id
            ),
        ),
        _listed(
            "Engagements de ce chapitre",
            (c["text"] + (f" ; vérifiable par : {c['check']}" if c["check"] else "") for c in own),
        ),
        _listed(
            "Engagements des autres chapitres",
            (f"{c['text']} : chapitre « {title.get(c['chapter'], '')} »" for c in others),
        ),
        _listed(
            "Tableaux de ce chapitre",
            (
                _OWN_TABLE.get(key, TABLES[key][0])
                for key, home in tables.items()
                if home == chapter_id
            ),
        ),
        _listed(
            "Tableaux des autres chapitres",
            (
                f"{TABLES[key][0]} : chapitre « {title.get(home, '')} »"
                for key, home in tables.items()
                if home != chapter_id
            ),
        ),
    ]
    return "\n\n".join(b for b in blocks if b) or "(aucune préparation)"
