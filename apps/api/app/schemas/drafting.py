"""What the models must return for a chapter and for the conformity matrix (lenient on form)."""

from typing import Any, Literal

from pydantic import BaseModel, Field, ValidationError, field_validator

from app.domain.missing import KINDS, MissingKind


def _strings(v: object) -> list[str]:
    return (
        [str(x) for x in v if isinstance(x, str | int | float) and str(x).strip()]
        if isinstance(v, list)
        else []
    )


def _valid(v: object, model: type[BaseModel]) -> list[Any]:
    kept = []
    for item in v if isinstance(v, list) else []:
        try:
            kept.append(model.model_validate(item))
        except ValidationError:
            continue
    return kept


class SourceUse(BaseModel):
    excerpt_id: str
    used_for: str = ""


class ToComplete(BaseModel):
    """A missing item and its drawer of the profile (``None``: the model did not say)."""

    text: str
    kind: MissingKind | None = None


def _to_complete(v: object) -> list[ToComplete]:
    if not isinstance(v, list):
        return []
    kept = []
    for item in v:
        if isinstance(item, str | int | float) and str(item).strip():
            kept.append(ToComplete(text=str(item).strip()))
        elif isinstance(item, dict) and str(item.get("text") or "").strip():
            kind = item.get("kind")
            kept.append(
                ToComplete(text=str(item["text"]).strip(), kind=kind if kind in KINDS else None)
            )
    return kept


class MarkerFillOut(BaseModel):
    """One sentence completed with the company's data (« Ce qu'il manque », ADR-048)."""

    sentence: str = Field(min_length=1)
    filled: bool = False


class PassageChange(BaseModel):
    passage: int
    action: Literal["replace", "remove", "add_after"] = "replace"
    text: str = ""


class MemoirChangeOut(BaseModel):
    """What the company asked of a chapter (ADR-078): the passages that change, and only them."""

    changes: list[PassageChange] = []
    answer: str = ""


class ChapterOut(BaseModel):
    markdown: str = Field(min_length=1)
    covered_requirements: list[str] = Field(default_factory=list)
    sources: list[SourceUse] = Field(default_factory=list)
    to_complete: list[ToComplete] = Field(default_factory=list)
    commitments: list[str] = Field(default_factory=list)

    @field_validator("covered_requirements", "commitments", mode="before")
    @classmethod
    def _lists(cls, v: object) -> list[str]:
        return _strings(v)

    @field_validator("to_complete", mode="before")
    @classmethod
    def _todos(cls, v: object) -> list[ToComplete]:
        return _to_complete(v)

    @field_validator("sources", mode="before")
    @classmethod
    def _sources(cls, v: object) -> list[Any]:
        return _valid(v, SourceUse)


class Crossing(BaseModel):
    """Two passages of the DCE that disagree, a thing asked and nowhere planned, a blurry limit
    (ADR-108). ``facts``: the numbers of the facts it rests on."""

    subject: str = Field(min_length=1)
    kind: Literal["contradiction", "absent", "unclear"]
    facts: list[str]
    consequence: str = ""
    action: Literal["say", "ask", "price"]
    text: str = Field(min_length=1)  # what the memoir says, or the question to the buyer
    chapter: int | None = None

    @field_validator("facts", mode="before")
    @classmethod
    def _refs(cls, v: object) -> list[str]:
        return [ref.strip("[] ") for ref in _strings(v)]


class PlannedCommitment(BaseModel):
    text: str = Field(min_length=1)
    check: str = ""  # how the buyer can verify it
    chapter: int | None = None


class ChapterAngle(BaseModel):
    chapter: int
    angle: str = Field(min_length=1)


class PreparationOut(BaseModel):
    """What is settled before the chapters are written (prompts/preparation_memoire.md)."""

    guiding_line: str = ""
    key_messages: list[str] = Field(default_factory=list)
    avoid: list[str] = Field(default_factory=list)
    crossings: list[Crossing] = Field(default_factory=list)
    commitments: list[PlannedCommitment] = Field(default_factory=list)
    chapters: list[ChapterAngle] = Field(default_factory=list)
    tables: dict[str, int] = Field(default_factory=dict)

    @field_validator("guiding_line", mode="before")
    @classmethod
    def _line(cls, v: object) -> str:
        return v.strip() if isinstance(v, str) else ""

    @field_validator("key_messages", "avoid", mode="before")
    @classmethod
    def _lists(cls, v: object) -> list[str]:
        return _strings(v)

    @field_validator("crossings", mode="before")
    @classmethod
    def _crossings(cls, v: object) -> list[Any]:
        return _valid(v, Crossing)

    @field_validator("commitments", mode="before")
    @classmethod
    def _commitments(cls, v: object) -> list[Any]:
        return _valid(v, PlannedCommitment)

    @field_validator("chapters", mode="before")
    @classmethod
    def _chapters(cls, v: object) -> list[Any]:
        return _valid(v, ChapterAngle)

    @field_validator("tables", mode="before")
    @classmethod
    def _tables(cls, v: object) -> dict[str, int]:
        found = v.items() if isinstance(v, dict) else ()
        return {str(k): n for k, n in found if isinstance(n, int)}


class ReviewScore(BaseModel):
    criterion: int
    score: float
    quote: str = ""
    why: str = ""
    improve: str = ""


class ReviewFinding(BaseModel):
    kind: Literal["contradiction", "unsupported", "repeated", "generic"]
    quotes: list[str]
    text: str = ""
    fix: str = ""

    @field_validator("quotes", mode="before")
    @classmethod
    def _quotes(cls, v: object) -> list[str]:
        return _strings(v)


class ReviewOut(BaseModel):
    """What a reader who did not write the memoir says of it (prompts/correcteur_memoire.md)."""

    scores: list[ReviewScore] = Field(default_factory=list)
    findings: list[ReviewFinding] = Field(default_factory=list)

    @field_validator("scores", mode="before")
    @classmethod
    def _scores(cls, v: object) -> list[Any]:
        return _valid(v, ReviewScore)

    @field_validator("findings", mode="before")
    @classmethod
    def _findings(cls, v: object) -> list[Any]:
        return _valid(v, ReviewFinding)


class MatrixItem(BaseModel):
    requirement_ref: str
    status: Literal["covered", "partial", "missing"] = "missing"
    section_id: str | None = None
    excerpt: str | None = None
    comment: str | None = None

    @field_validator("status", mode="before")
    @classmethod
    def _status(cls, v: object) -> str:
        return v if v in ("covered", "partial", "missing") else "missing"


class MatrixOut(BaseModel):
    items: list[MatrixItem] = Field(default_factory=list)

    @field_validator("items", mode="before")
    @classmethod
    def _items(cls, v: object) -> list[Any]:
        return _valid(v, MatrixItem)
