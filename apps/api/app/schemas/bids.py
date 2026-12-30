import uuid
from datetime import datetime
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field, StringConstraints, model_validator

from app.domain.analysis_points import ALL, POINTS

BidStatus = Literal["to_review", "in_progress", "submitted", "won", "lost", "dropped"]
# a public tender, or a company asking for a quote on part of a lot (ADR-052)
BidKind = Literal["tender", "consultation"]
DceKind = Literal["rc", "ccap", "cctp", "ae", "bpu", "dpgf", "dqe", "annex", "other"]
Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=300)]
LongText = Annotated[str, StringConstraints(strip_whitespace=True, max_length=5000)]
# one lot, or several titles written as in the DCE (ADR-107)
Lots = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=5000)]


class BidIn(BaseModel):
    kind: BidKind = "tender"
    # a consultation may start from its documents alone: its title is read in them (25/11)
    title: Text | None = None
    buyer_name: Text | None = None
    reference: Text | None = None
    deadline_at: datetime | None = None
    lot_label: Lots | None = None
    contact_name: Text | None = None
    contact_email: EmailStr | None = None
    contact_phone: Text | None = None
    client_address: LongText | None = None
    site_address: LongText | None = None

    @model_validator(mode="after")
    def _tender_has_title(self) -> "BidIn":
        if self.kind == "tender" and not self.title:
            raise ValueError("L'intitulé du marché est obligatoire.")
        return self


class BidPatch(BaseModel):
    """Partial update: only the fields sent are changed."""

    title: Text | None = None
    buyer_name: Text | None = None
    reference: Text | None = None
    deadline_at: datetime | None = None
    lot_label: Lots | None = None
    contact_name: Text | None = None
    contact_email: EmailStr | None = None
    contact_phone: Text | None = None
    client_address: LongText | None = None
    site_address: LongText | None = None
    status: BidStatus | None = None
    submitted_amount_cents: Annotated[int, Field(ge=0, le=10**13)] | None = None
    result_rank: Annotated[int, Field(ge=1, le=1000)] | None = None
    result_notes: LongText | None = None
    minutes_with_pilao: Annotated[int, Field(ge=0, le=100_000)] | None = None
    minutes_usual: Annotated[int, Field(ge=0, le=100_000)] | None = None


class BidProgressOut(BaseModel):
    """Where the dossier stands, computed when read (the marks on the dossier's tabs)."""

    dce_ready: bool
    analysis_ready: bool
    memoir_ready: bool
    documents_ready: bool
    exported: bool
    blocking_points: int
    documents_missing: int = 0  # what DC1, DC2… still ask (ADR-078)
    to_fill: int = 0  # the step « À remplir » (ADR-100): questions left…
    to_confirm: int = 0  # … and values or promises to accept
    price_files: int = 0  # BPU / DPGF / DQE of the DCE: the « Prix » step exists (ADR-053)
    prices_ready: bool = False  # every price file read, no line left without a price


DeadlineTake = Literal["dce", "former", "current"]


class DeadlineNoteOut(BaseModel):
    """What to say of a dossier's date (ADR-075): it moved, or the DCE gives another one."""

    state: Literal["moved", "differs"]
    # who set the date of today; None: the notice, or the user when they opened the dossier
    by: Literal["dce", "comment", "platform", "notice", "user"] | None
    former: datetime | None  # moved: the date before
    read: datetime | None  # differs: the date of the DCE
    source: "SourceOut | None"


class DeadlineIn(BaseModel):
    take: DeadlineTake


class BidOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    kind: BidKind = "tender"
    title: str
    buyer_name: str | None
    contact_name: str | None = None
    contact_email: str | None = None
    contact_phone: str | None = None
    client_address: str | None = None
    site_address: str | None = None
    facts_sources: dict[str, Any] = Field(default_factory=dict)  # where each fact was read
    reference: str | None
    deadline_at: datetime | None
    status: BidStatus
    lot_label: str | None
    submitted_amount_cents: int | None
    result_rank: int | None
    result_notes: str | None
    minutes_with_pilao: int | None = None
    minutes_usual: int | None = None
    archived_at: datetime | None = None
    created_at: datetime
    progress: BidProgressOut | None = None  # the dossier page only, not the list
    deadline: DeadlineNoteOut | None = None  # the dossier page only too


class BidItemOut(BidOut):
    """A line of the list: the dossier and where it stands (as on the dashboard)."""

    done: list[Literal["dce", "analysis", "memoir", "prices", "quote", "submitted"]]
    next_step: str | None
    waiting: bool  # Pilao is working on it


class DceFileOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    file_id: uuid.UUID
    path: str
    detected_kind: DceKind
    kind_source: str
    kind_confirmed: bool
    page_count: int | None
    ocr_used: bool
    text_status: str
    text_error: str | None
    paginated: bool


class DcePageOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    page: int
    text: str
    ocr_used: bool


class DceVersionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    version: int
    status: Literal["pending", "processing", "ready", "error"]
    error: str | None
    skipped: list[dict[str, Any]]
    diff: dict[str, Any] | None
    diff_summary: str | None
    created_at: datetime
    # deposited, retrieved by the robot, or an update found by its watch (« Récupération des DCE »)
    origin: Literal["deposit", "retrieval", "update", "mail", "library"] = "deposit"
    source_url: str | None = None
    uploaded_by_name: str | None = None
    # forgotten pieces added afterwards (the last time): the analysis may need an update
    completed_at: datetime | None = None
    files: list[DceFileOut] = Field(default_factory=list)


class DceKindIn(BaseModel):
    kind: DceKind


class SourceOut(BaseModel):
    file: str
    page: int | None
    dce_file_id: uuid.UUID


class RequirementOut(BaseModel):
    id: uuid.UUID
    ref: str
    text: str
    category: str
    importance: str
    source: SourceOut | None


class DocumentCheckOut(BaseModel):
    name: str
    phase: str
    compliance_kind: str | None
    status: str
    detail: str


class FactorOut(BaseModel):
    label: str
    status: Literal["ok", "warning", "blocking", "unknown"]
    detail: str


class GoNoGoOut(BaseModel):
    score: int
    verdict: Literal["go", "to_study", "no_go"]
    factors: list[FactorOut]
    disclaimer: str


class LotOut(BaseModel):
    label: str
    amount_eur_ht: float | None
    fits: bool  # it names a trade of the company
    chosen: bool


class LotsOut(BaseModel):
    """The lots of the market and the ones the company answers (ADR-107)."""

    asked: bool  # none chosen yet: no opinion is given
    read_again: bool  # the DCE was read for other lots than the ones chosen
    choices: list[LotOut]


class FrameworkAmountsOut(BaseModel):
    """An accord-cadre's minimum and maximum (« De 80 000 € à 170 000 € HT par an »)."""

    minimum_eur_ht: float | None
    maximum_eur_ht: float | None
    per_year: bool | None
    label: str
    source: SourceOut | None


class ImposedFontOut(BaseModel):
    name: str | None
    size: float | None


class AnalysisCommentIn(BaseModel):
    """A comment on one point of the analysis (ADR-068)."""

    point: str
    item: str | None = None  # one requirement (its number), document (its name), watch point
    text: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1000)]
    later: bool = False  # not read now: free, given to the next whole analysis (ADR-074)

    @model_validator(mode="after")
    def _known(self) -> "AnalysisCommentIn":
        if self.later and self.point == ALL and self.item is None:
            return self
        point = POINTS.get(self.point)
        if point is None:
            raise ValueError("point inconnu")
        if self.item is not None and point.item_key is None:
            raise ValueError("ce point n'a pas d'élément")
        if self.item is None and self.point == "requirements":
            raise ValueError("précisez l'exigence commentée")
        return self


class AnalysisRunIn(BaseModel):
    """The whole analysis again, with what the company says about it."""

    comment: (
        Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1000)]
        | None
    ) = None


class AnalysisCommentOut(BaseModel):
    id: uuid.UUID
    point: str
    item: str | None
    # the item to show it under: its new text once corrected, None when it left the sheet
    shown_item: str | None
    label: str
    text: str
    author: str | None
    created_at: datetime
    status: Literal["reading", "done", "error"]
    error: str | None
    verdict: Literal["fixed", "company", "kept", "answered", "noted"] | None
    answer: str | None
    source: SourceOut | None
    set_aside: bool
    wider: bool
    undoable: bool  # its correction is in the analysis shown
    can_keep: bool  # « Garder ma version »
    can_validate: bool  # « Valider »: a note on a point, read now for the price of a comment
    waiting: bool  # not read yet: the next whole analysis takes it (ADR-074)
    # what the latest whole analysis did of it; None: none ran since
    follow_up: (
        Literal[
            "carried",
            "conflict",
            "newer",
            "gone",
            "applied",
            "contradicted",
            "not_found",
            "replaced",
            "silent",
        ]
        | None
    )


class AnalysisChangeOut(BaseModel):
    """What this analysis says that the one before did not (ADR-077)."""

    kind: Literal["new", "changed", "gone"]
    label: str
    before: str | None
    after: str | None
    source: SourceOut | None


class AnalysisOut(BaseModel):
    id: uuid.UUID
    status: Literal["pending", "processing", "ready", "error", "waiting_credits"]
    error: str | None
    dce_version: int
    data: dict[str, Any] | None
    requirements: list[RequirementOut]
    warnings: list[str]
    model: str | None
    prompt_version: str | None
    created_at: datetime
    documents: list[DocumentCheckOut] = Field(default_factory=list)
    go_no_go: GoNoGoOut | None = None  # none while the lots are asked
    lots: LotsOut | None = None  # when the market has several
    framework_amounts: FrameworkAmountsOut | None = None
    imposed_font: ImposedFontOut | None = None  # read from the memoir format constraints
    comments: list[AnalysisCommentOut] = Field(default_factory=list)  # ADR-068
    changes: list[AnalysisChangeOut] = Field(default_factory=list)  # since the one before
    memoir_started: bool = False  # its chapters already written do not follow a correction
