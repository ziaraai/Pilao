"""What the pre-filled documents and the memoir still ask, as the assistant says it (ADR-078)."""

from collections.abc import Collection, Iterable
from dataclasses import dataclass, field
from typing import Any

from app.db.models import GeneratedDocument
from app.domain.form_lines import hint
from app.exports.dc_forms import FORMS
from app.exports.docx_builder import Line
from app.schemas.missing import MissingItemOut
from app.schemas.to_fill import ToFillRowOut
from app.services import commitment, document_answers
from app.services.assistant.facts import said


@dataclass
class Gap:
    key: str
    label: str
    text: str
    line: Line | None = None  # in the documents
    item: MissingItemOut | None = None  # in the memoir
    row: ToFillRowOut | None = None  # in the table of the step « À remplir » (ADR-100)
    documents: list[str] = field(default_factory=list)

    @property
    def open(self) -> bool:
        """Still asked; a line already filled can be corrected."""
        if self.row is not None:
            return self.row.state != "ok"
        return self.item is not None or (self.line is not None and self.line.value is None)


def name_of(kind: str) -> str:
    return commitment.LABEL if kind == commitment.KIND else FORMS[kind][0].split(" — ")[0]


def lines_of(made: Iterable[GeneratedDocument], sees_prices: bool) -> dict[str, Gap]:
    out: dict[str, Gap] = {}
    for doc in made:
        for line in document_answers.shown_lines(doc, sees_prices):
            gap = out.setdefault(line.key, Gap(line.key, line.label, line.text, line))
            gap.documents.append(name_of(doc.kind))
    return out


def asked_by(
    made: Iterable[GeneratedDocument], sees_prices: bool, besides: Collection[str] = ()
) -> list[dict[str, Any]]:
    """What these documents still ask (``besides`` what is told elsewhere), with the words to
    explain it."""
    out = []
    for gap in lines_of(made, sees_prices).values():
        if gap.line is None or not gap.open or gap.key in besides:
            continue
        known = hint(gap.key)
        out.append(
            said(
                manque=gap.label,
                dans=", ".join(gap.documents),
                explication=known.help if known else None,
                exemple=known.example if known else None,
                cases_a_cocher=list(gap.line.options) or None,
            )
        )
    return out
