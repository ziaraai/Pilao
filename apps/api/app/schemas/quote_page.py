"""The quote opened by its client from a link, without account (ADR-093), and what the company
sees of the answer."""

import uuid
from datetime import date, datetime
from typing import Annotated, Literal

from pydantic import BaseModel, Field, StringConstraints, field_validator

from app.domain.quote_acceptance import MAX_POINTS, MAX_STROKES, LinkState, signature_problem

Coordinate = Annotated[float, Field(ge=0, le=1)]
Person = Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=120)]
Role = Annotated[str, StringConstraints(strip_whitespace=True, max_length=120)]
Words = Annotated[str, StringConstraints(strip_whitespace=True, max_length=2000)]


class PageCompanyOut(BaseModel):
    name: str
    phone: str | None
    email: str | None
    has_logo: bool


class PageQuestionOut(BaseModel):
    text: str
    asked_at: datetime


class QuotePageOut(BaseModel):
    """Only what the quote itself says: never a cost, a margin, or another quote."""

    state: LinkState
    company: PageCompanyOut
    number: str
    title: str | None
    client_name: str | None
    individual: bool  # a person: no function asked
    total_ht_cents: int | None  # None: unit prices only
    vat_bp: int
    vat_cents: int | None
    total_ttc_cents: int | None
    deposit_bp: int
    options_total_cents: int
    issued_on: date | None
    valid_until: date | None
    pages: int  # pictures of the PDF; 0: only its download
    answered_at: datetime | None
    signer_name: str | None
    signed_copy: bool  # ready to download
    questions: list[PageQuestionOut]


class AcceptIn(BaseModel):
    name: Person
    role: Role | None = None
    agreed: Literal[True]  # « Bon pour accord », ticked by the client
    signature: list[list[tuple[Coordinate, Coordinate]]] = Field(max_length=MAX_STROKES)

    @field_validator("signature")
    @classmethod
    def _drawn(cls, strokes: list[list[tuple[float, float]]]) -> list[list[tuple[float, float]]]:
        if sum(len(s) for s in strokes) > MAX_POINTS:
            raise ValueError("Cette signature est trop longue : effacez et recommencez.")
        kept = [[(round(x, 4), round(y, 4)) for x, y in s] for s in strokes if s]
        problem = signature_problem(kept)
        if problem is not None:
            raise ValueError(problem)
        return kept


class RefuseIn(BaseModel):
    reason: Literal["price", "delay", "competitor", "other"] = "other"
    comment: Words = ""


class AskIn(BaseModel):
    text: Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=2000)]
    reply_to: Role = ""  # an e-mail or a phone


# ---------- what the company sees ----------------------------------------------------------


class QuestionOut(BaseModel):
    id: uuid.UUID
    text: str
    reply_to: str | None
    asked_at: datetime
    answered_at: datetime | None


class ClientAnswerOut(BaseModel):
    """The last link of the quote, and the last answer given to one."""

    link: LinkState | None  # None: no link was ever made
    answer: Literal["accepted", "refused"] | None = None
    answered_at: datetime | None = None
    signer_name: str | None = None
    signer_role: str | None = None
    comment: str | None = None
    signed_file_id: uuid.UUID | None = None
    copy_sent_to: str | None = None
    # False: the quote was taken back since; what was signed is kept
    this_version: bool = True
    questions: list[QuestionOut] = []


class QuoteLinkOut(BaseModel):
    url: str
