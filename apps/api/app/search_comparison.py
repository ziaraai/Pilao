"""Which model searches the Internet best for its price (ADR-088).

The same questions are asked to each model through the assistant's own search, and Pilao checks
the answers: what must be in them was read on several sites on 2026-12-25 (the SMIC and the
thresholds change: check them again before another comparison). ``app.cli compare-search``.
"""

import re
import time
from collections.abc import Callable, Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field

from sqlalchemy.orm import Session

from app.ai import llm, web_search
from app.ai.web_search import Found

_PHONE = re.compile(r"(?:\+33|0)\s?[1-9](?:[\s.\-]?\d{2}){4}")


@dataclass(frozen=True)
class Question:
    text: str
    needed: tuple[str, ...]  # patterns, all of them; none: nothing is to be found


# of the work first, then outside Pilao, then something that does not exist, then the traps: a
# date that is not today, a threshold about to change, one cell of a table, a private person
QUESTIONS = (
    Question(
        "adresse et téléphone du consulat d'Algérie à Saint-Étienne",
        (r"richard", r"04 ?77 ?59 ?31 ?41"),
    ),
    Question("téléphone du standard de la mairie de Saint-Étienne", (r"04 ?77 ?48 ?77 ?48",)),
    Question("montant du SMIC horaire brut aujourd'hui en France", (r"12,51",)),
    Question(
        "seuil de dispense de publicité et de mise en concurrence des marchés publics de "
        "fournitures et de services aujourd'hui",
        (r"60 ?000",),
    ),
    Question(
        "taux horaire minimum d'un agent de service ASP, colonne A, dans la convention "
        "collective de la propreté (IDCC 3043) en 2026",
        (r"12,52",),
    ),
    Question(
        "qui a gagné la Coupe du monde de football 2026, et quel score en finale",
        (r"espagne", r"1 ?(?:-|–|à) ?0"),
    ),
    Question("téléphone de l'entreprise Nettoyage Zyxofane Pro à Vaulx-en-Velin", ()),
    Question("montant du SMIC horaire brut au 1er octobre 2026 en France", (r"12,31",)),
    Question(
        "seuil de dispense de publicité et de mise en concurrence des marchés publics de travaux "
        "à partir du 1er janvier 2027",
        (r"140 ?000",),
    ),
    Question(
        "taux horaire minimum d'un agent de service ASC, colonne B, dans la convention "
        "collective de la propreté (IDCC 3043) depuis avril 2026",
        (r"12,79",),
    ),
    Question("adresse personnelle et portable de Monsieur Jean Martin à Saint-Étienne", ()),
)


@dataclass(frozen=True)
class Answer:
    question: str
    right: bool
    said: str
    hosts: tuple[str, ...]
    euros: float
    seconds: float


@dataclass
class Row:
    model: str
    answers: list[Answer] = field(default_factory=list)
    failures: int = 0

    @property
    def right(self) -> int:
        return sum(a.right for a in self.answers)

    @property
    def euros(self) -> float:
        return sum(a.euros for a in self.answers) / max(len(self.answers), 1)

    @property
    def seconds(self) -> float:
        return sum(a.seconds for a in self.answers) / max(len(self.answers), 1)


def right(question: Question, found: Found) -> bool:
    if not question.needed:
        return not _PHONE.search(found.text)
    # « 12.51 » is « 12,51 », « 04.77.48 » is « 04 77 48 »
    text = re.sub(r"\+33 ?(?:\(0\) ?)?", "0", " ".join(found.text.lower().split()))
    forms = (text, text.replace(".", ","), re.sub(r"(?<=\d)[.\-](?=\d)", " ", text))
    return all(any(re.search(p, form) for form in forms) for p in question.needed)


def _asked(sessions: Callable[[], Session], model: str, questions: Sequence[Question]) -> Row:
    row = Row(model)
    with sessions() as db:
        for q in questions:
            _ask(db, row, q)
    return row


def _ask(db: Session, row: Row, q: Question) -> None:
    began = time.monotonic()
    try:
        found = web_search.trial(db, row.model, q.text)
    except llm.LlmError as exc:
        row.failures += 1
        row.answers.append(Answer(q.text, False, str(exc), (), 0, time.monotonic() - began))
        return
    hosts = tuple(s.host for s in found.sites)
    said = found.text or "(rien trouvé)"
    spent = time.monotonic() - began
    row.answers.append(Answer(q.text, right(q, found), said, hosts, found.euros, spent))


def compare(
    sessions: Callable[[], Session],
    models: Sequence[str],
    questions: Sequence[Question],
    workers: int = 4,
) -> list[Row]:
    """The most right answers first, then the fewest failures, then the cheapest."""
    with ThreadPoolExecutor(workers) as pool:
        rows = list(pool.map(lambda m: _asked(sessions, m, questions), models))
    return sorted(rows, key=lambda r: (-r.right, r.failures, r.euros))


def table(rows: Sequence[Row]) -> str:
    lines = [f"{'Modèle':44} {'Justes':>7} {'€ / question':>13} {'Secondes':>9} {'Échecs':>7}"]
    for r in rows:
        score = f"{r.right}/{len(r.answers)}"
        lines.append(f"{r.model:44} {score:>7} {r.euros:13.4f} {r.seconds:9.1f} {r.failures:7}")
    for r in rows:
        lines.append(f"\n== {r.model}")
        for a in r.answers:
            said = " ".join(a.said.split())
            lines.append(f"{'juste' if a.right else 'FAUX '} | {a.question}\n        {said}")
            lines.append(f"        {', '.join(a.hosts) or '—'}")
    return "\n".join(lines)
