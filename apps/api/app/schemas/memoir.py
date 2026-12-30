import uuid
from datetime import datetime
from typing import Annotated, Any, Literal

from pydantic import BaseModel, Field, StringConstraints

from app.domain.memoir_layout import Template

Title = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=300)]


class OutlineSectionIn(BaseModel):
    id: uuid.UUID | None = None  # None = new chapter
    title: Title
    requirement_refs: list[str] = Field(default_factory=list, max_length=500)
    word_budget: int = Field(default=400, ge=50, le=10_000)


class OutlineIn(BaseModel):
    sections: list[OutlineSectionIn] = Field(min_length=1, max_length=60)


class ReferencesIn(BaseModel):
    reference_ids: list[uuid.UUID] = Field(default_factory=list, max_length=20)


class RegenerateIn(BaseModel):
    instruction: str | None = Field(default=None, max_length=2000)
    # "compléter ce point" (US-4.3 CA2): requirements to hand to this chapter as well
    add_requirement_refs: list[str] = Field(default_factory=list, max_length=50)


class SectionEditIn(BaseModel):
    body_md: str = Field(max_length=60_000)  # the chapter without its title (kept from the plan)
    base_revision: int = Field(ge=0)  # the revision the user started from


class MemoirCommentIn(BaseModel):
    """What the company says about a passage (its words and its place), or about the chapter."""

    text: str = Field(min_length=1, max_length=2000)
    passage: str | None = Field(default=None, min_length=1, max_length=20_000)
    place: int | None = Field(default=None, ge=0)


class MemoirCommentOut(BaseModel):
    id: uuid.UUID
    text: str
    passage: str | None
    place: int | None
    status: Literal["working", "done", "error"]
    error: str | None
    outcome: Literal["changed", "unchanged"] | None
    answer: str | None
    new_text: list[str]  # the passages as they were rewritten: where to show the answer
    old_text: list[str]  # the same passages before, in the same order (ADR-106)
    can_undo: bool
    undone: bool
    kept: bool
    created_at: datetime


class ReadIn(BaseModel):
    revision: int = Field(ge=0)  # the text on the screen


Term = Annotated[str, StringConstraints(min_length=1, max_length=300)]


class ConfirmIn(BaseModel):
    """The figures and the names the company says are right."""

    terms: list[Term] = Field(min_length=1, max_length=50)


class RestoreIn(BaseModel):
    base_revision: int = Field(ge=0)


class RevisionOut(BaseModel):
    id: uuid.UUID
    revision: int
    origin: Literal["generated", "edited", "restored"]
    created_at: datetime
    author: str | None  # None: drafted by Pilao
    instruction: str | None
    model: str | None
    words: int
    content_md: str


class MemoirVersionOut(BaseModel):
    id: uuid.UUID
    version: int
    status: Literal["draft", "generating", "ready", "exported"]
    created_at: datetime
    chapters: int
    drafted: int


class SectionOut(BaseModel):
    id: uuid.UUID
    position: int
    title: str
    criterion_ref: str | None
    criterion_weight: float | None
    requirement_refs: list[str]
    word_budget: int
    status: str
    error: str | None
    content_md: str | None
    flags: list[dict[str, Any]]
    sources: list[dict[str, Any]]
    covered_refs: list[str]
    edited_by_user: bool
    revision: int
    read: bool  # the company has read this very text (ADR-106)
    relaunch_free: bool = False  # lot 4: relaunching this failed chapter costs nothing
    comments: list[MemoirCommentOut] = []  # the oldest first (ADR-078)


class ReferenceChoiceOut(BaseModel):
    id: uuid.UUID
    client_name: str
    title: str
    year: int | None
    amount_cents: int | None
    score: float | None
    reasons: list[str]
    selected: bool


class LayoutIn(BaseModel):
    template: Template
    cover: bool
    contents: bool
    requirements: bool  # the table « Correspondance avec les exigences du CCTP »


class LayoutOut(LayoutIn):
    chosen: bool  # by the company, for this memoir or the last one; else proposed


class MemoirOut(BaseModel):
    id: uuid.UUID
    version: int
    status: Literal["draft", "generating", "ready", "exported"]
    outline_source: Literal["rc_imposed", "org_template", "sector_default"]
    max_pages: int | None
    word_budget: int
    sections: list[SectionOut]
    references: list[ReferenceChoiceOut]
    unassigned_requirements: list[str]
    conformity_status: Literal["none", "pending", "ready", "error", "stale"]
    conformity_error: str | None
    review_status: Literal["none", "pending", "ready", "error", "stale"]
    drafted_words: int
    estimated_pages: int | None  # None until a chapter is drafted (US-4.2 CA5)
    page_warning: str | None
    layout: LayoutOut
    created_at: datetime


class SourceRef(BaseModel):
    file: str
    page: int | None
    dce_file_id: uuid.UUID


class ConformityItemOut(BaseModel):
    requirement_ref: str
    requirement_text: str
    importance: str
    source: SourceRef | None
    status: Literal["covered", "partial", "missing"]
    method: Literal["ai", "declared"]
    excerpt: str | None
    comment: str | None
    section_id: uuid.UUID | None
    section_title: str | None
    # the chapter "compléter ce point" regenerates: the one quoted, else the one in the outline
    target_section_id: uuid.UUID | None


class ConformityOut(BaseModel):
    status: Literal["none", "pending", "ready", "error", "stale"]
    error: str | None
    counts: dict[str, int]
    items: list[ConformityItemOut]  # missing first, then partial, then covered (US-4.3 CA2)


class ReviewQuoteOut(BaseModel):
    section_id: uuid.UUID
    section_title: str
    text: str
    # the passage that holds these words, and its place: what a correction is asked on
    passage: str
    place: int


class ReviewFindingOut(BaseModel):
    kind: Literal["contradiction", "unsupported", "repeated", "generic"]
    quotes: list[ReviewQuoteOut]
    text: str
    fix: str


class ReviewScoreOut(BaseModel):
    criterion: str
    score: float | None  # out of 10; none when the reader could quote nothing
    quote: str | None
    section_id: uuid.UUID | None
    why: str
    improve: str


class MemoirReviewOut(BaseModel):
    """The memoir read by someone who did not write it (ADR-108)."""

    status: Literal["none", "pending", "ready", "error", "stale"]
    error: str | None
    scores: list[ReviewScoreOut]
    findings: list[ReviewFindingOut]


class DceFactOut(BaseModel):
    text: str
    file: str | None
    page: int | None
    dce_file_id: uuid.UUID | None  # none: a file that is no longer in the DCE


class CrossingOut(BaseModel):
    subject: str
    kind: str
    facts: list[DceFactOut]
    consequence: str
    action: Literal["say", "ask", "price"]
    text: str


class PlannedCommitmentOut(BaseModel):
    text: str
    check: str
    state: Literal["held", "to_confirm", "to_complete"]


class MemoirPreparationOut(BaseModel):
    """What Pilao settled before writing (ADR-108): read, not changed."""

    guiding_line: str | None
    crossings: list[CrossingOut]
    commitments: list[PlannedCommitmentOut]
