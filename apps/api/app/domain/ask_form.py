"""« Faire remplir par quelqu'un » (US-4.14, ADR-101): what the Word with yellow boxes asks, and
what comes back. The question is on the left, the box on the right; a list is a table."""

from dataclasses import dataclass, field


@dataclass(frozen=True)
class Ask:
    key: str  # of the step « À remplir »
    label: str  # how the answer is recognized when the Word comes back
    help: str | None = None
    example: str | None = None


@dataclass(frozen=True)
class AskTable:
    title: str
    intro: str
    headers: tuple[str, ...]
    rows: tuple[tuple[str, ...], ...]  # what the profile already says: only the holes are asked
    ids: tuple[str | None, ...]  # the line of the profile behind each row, kept in the file
    blanks: int
    wide: bool = False  # on a page laid on its side


@dataclass(frozen=True)
class AskForm:
    about: str  # the dossier (or the profile) it was made for, kept in the file's properties
    title: str
    subtitle: str
    company: str
    questions: tuple[tuple[str, tuple[Ask, ...]], ...]  # by theme
    tables: tuple[AskTable, ...]
    papers: tuple[str, ...]  # to send with it

    @property
    def empty(self) -> bool:
        """Nothing is missing: there is nothing to give to anyone."""
        return not (self.questions or self.tables or self.papers)


@dataclass
class FilledTable:
    headers: list[str]
    rows: list[list[str]]
    ids: list[str | None]


@dataclass
class FilledForm:
    """The Word as someone gave it back, nothing recognized yet."""

    about: str | None = None
    answers: list[tuple[str, str]] = field(default_factory=list)  # (question, what is written)
    tables: list[FilledTable] = field(default_factory=list)


MARK = "pilao_"  # the bookmark that says which line of the profile a row completes
QUESTION, ANSWER = "Question", "Votre réponse"
