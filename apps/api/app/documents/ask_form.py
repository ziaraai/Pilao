"""The Word with yellow boxes, given back filled (ADR-101). A file from outside: only a real Word
is opened, only its tables are read, within bounds."""

import io
import zipfile
from typing import Any

from docx import Document
from docx.oxml.ns import qn

from app.core.errors import ApiError
from app.domain.ask_form import MARK, FilledForm, FilledTable
from app.domain.filetypes import DOCX, detect

MAX_BYTES = 20 * 1024 * 1024
MAX_UNZIPPED = 60 * 1024 * 1024
MAX_TABLES, MAX_ROWS, MAX_COLUMNS = 80, 300, 20
MAX_TEXT = 2000  # of one box, as in the step « À remplir »

NOT_A_WORD = "Déposez le Word de Pilao une fois rempli (.docx), pas un PDF ni une photo."
TOO_BIG = "Ce Word est trop lourd : enlevez-en les images."


def _weigh(content: bytes) -> None:
    if len(content) > MAX_BYTES:
        raise ApiError(413, "file_too_large", TOO_BIG)
    kind = detect(io.BytesIO(content))
    if kind is None or kind.mime != DOCX.mime:
        raise ApiError(422, "not_a_word", NOT_A_WORD)
    with zipfile.ZipFile(io.BytesIO(content)) as packed:
        if sum(entry.file_size for entry in packed.infolist()) > MAX_UNZIPPED:
            raise ApiError(413, "file_too_large", TOO_BIG)


def _text(cell: Any) -> str:
    lines = (p.text.strip() for p in cell.paragraphs)
    return "\n".join(line for line in lines if line)[:MAX_TEXT]


def _line_of(row: Any) -> str | None:
    """The line of the profile a row was made from."""
    names = (mark.get(qn("w:name"), "") for mark in row._tr.iter(qn("w:bookmarkStart")))
    return next((name.removeprefix(MARK) for name in names if name.startswith(MARK)), None)


def read(content: bytes) -> FilledForm:
    _weigh(content)
    try:
        return _read(Document(io.BytesIO(content)))
    except Exception as exc:
        raise ApiError(422, "not_a_word", NOT_A_WORD) from exc


def _read(doc: Any) -> FilledForm:
    form = FilledForm(about=doc.core_properties.identifier or None)
    for table in doc.tables[:MAX_TABLES]:
        kept = list(table.rows)[: MAX_ROWS + 1]
        rows = [row.cells[:MAX_COLUMNS] for row in kept]
        if not rows:
            continue
        if all(len(cells) == 2 for cells in rows):
            for left, right in rows[1:]:
                label = next((p.text.strip() for p in left.paragraphs if p.text.strip()), "")
                if answer := _text(right):
                    form.answers.append((label[:300], answer))
        else:
            form.tables.append(
                FilledTable(
                    headers=[_text(cell) for cell in rows[0]],
                    rows=[[_text(cell) for cell in cells] for cells in rows[1:]],
                    ids=[_line_of(row) for row in kept[1:]],
                )
            )
    return form
