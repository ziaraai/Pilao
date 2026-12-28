"""The CRM module, lot 1 (ADR-058): clients, quotes, contracts, dashboard."""

import re
import uuid
from datetime import date, datetime
from typing import Annotated, Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    EmailStr,
    Field,
    StringConstraints,
    field_validator,
    model_validator,
)

from app.domain.crm_billing import VAT_RATES
from app.schemas.auth import siret_ok
from app.schemas.crm_billing import clean_vat_number
from app.schemas.quote_page import ClientAnswerOut
from app.schemas.quotes import AddedLineIn, QuoteNumber, QuoteOut

ClientKind = Literal["company", "public", "individual"]
Short = Annotated[str, StringConstraints(strip_whitespace=True, max_length=200)]
Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
Long = Annotated[str, StringConstraints(strip_whitespace=True, max_length=4000)]


def _blank_to_none(value: object) -> object:
    """A field emptied on the screen comes as "": it means « nothing »."""
    if isinstance(value, str) and not value.strip():
        return None
    return value


class ClientIn(BaseModel):
    kind: ClientKind = "company"
    name: Name
    siret: str | None = None
    address_line: Short | None = None
    postal_code: Annotated[str, StringConstraints(strip_whitespace=True, max_length=10)] | None = (
        None
    )
    city: Short | None = None
    phone: Annotated[str, StringConstraints(strip_whitespace=True, max_length=40)] | None = None
    email: EmailStr | None = None
    notes: Long | None = None
    vat_number: str | None = None  # lot 3: on its invoices

    @field_validator(
        "siret",
        "address_line",
        "postal_code",
        "city",
        "phone",
        "email",
        "notes",
        "vat_number",
        mode="before",
    )
    @classmethod
    def _empty(cls, value: object) -> object:
        return _blank_to_none(value)

    @field_validator("vat_number")
    @classmethod
    def _vat(cls, value: str | None) -> str | None:
        return clean_vat_number(value)

    @field_validator("siret")
    @classmethod
    def _siret(cls, value: str | None) -> str | None:
        if value is None:
            return None
        digits = re.sub(r"\s+", "", value)
        if not siret_ok(digits):
            raise ValueError("SIRET invalide : 14 chiffres attendus.")
        return digits


class ContactIn(BaseModel):
    name: Name
    role: Short | None = None
    email: EmailStr | None = None
    phone: Annotated[str, StringConstraints(strip_whitespace=True, max_length=40)] | None = None

    @field_validator("role", "email", "phone", mode="before")
    @classmethod
    def _empty(cls, value: object) -> object:
        return _blank_to_none(value)


class ContactOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    name: str
    role: str | None
    email: str | None
    phone: str | None


class SiteIn(BaseModel):
    name: Name
    address_line: Short | None = None
    postal_code: Annotated[str, StringConstraints(strip_whitespace=True, max_length=10)] | None = (
        None
    )
    city: Short | None = None

    @field_validator("address_line", "postal_code", "city", mode="before")
    @classmethod
    def _empty(cls, value: object) -> object:
        return _blank_to_none(value)


class SiteOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    name: str
    address_line: str | None
    postal_code: str | None
    city: str | None


class NoteIn(BaseModel):
    body: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=4000)]


class NoteOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    body: str
    created_at: datetime


class HistoryItemOut(BaseModel):
    """One line of a client's history: a quote, a contract, a dossier or a note."""

    kind: Literal["quote", "contract", "bid", "note"]
    id: uuid.UUID
    at: datetime
    title: str
    detail: str | None = None


class ClientItemOut(BaseModel):
    id: uuid.UUID
    kind: ClientKind
    name: str
    city: str | None
    phone: str | None
    open_quotes: int  # draft or sent
    active_contracts: int
    signed_ht_cents: int  # accepted quotes + active contracts over a year
    invoiced_12m_ht_cents: int = 0  # invoices issued over 365 days, credit notes deducted
    to_collect_ttc_cents: int = 0  # what its issued invoices still wait for


class ClientOut(BaseModel):
    id: uuid.UUID
    kind: ClientKind
    name: str
    siret: str | None
    address_line: str | None
    postal_code: str | None
    city: str | None
    phone: str | None
    email: str | None
    notes: str | None
    vat_number: str | None
    archived_at: datetime | None
    contacts: list[ContactOut]
    sites: list[SiteOut]
    history: list[HistoryItemOut]


class CompanyFoundOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    siret: str
    name: str
    address_line: str | None
    postal_code: str | None
    city: str | None


class CompanySearchOut(BaseModel):
    """``available=False``: the registry could not be asked; the user types the client in."""

    available: bool
    results: list[CompanyFoundOut] = Field(default_factory=list)


# ---------- quotes (one register with the consultations' quotes) ----------------------------

QuoteStage = Literal["draft", "sent", "accepted", "lost"]
QuoteFilter = Literal[QuoteStage, "open"]  # open: a draft, or sent and waiting for its answer
LostReason = Literal["price", "delay", "competitor", "no_follow_up", "other"]


def no_total_below_zero(lines: list[AddedLineIn]) -> None:
    """A discount never exceeds the quote."""
    if sum(line.quantity * line.price_cents for line in lines if not line.option) < 0:
        raise ValueError("La remise dépasse le montant du devis.")


class CrmQuoteIn(BaseModel):
    """A quote made in the CRM: a client, an object and its lines (a lump-sum quote)."""

    client_id: uuid.UUID
    site_id: uuid.UUID | None = None
    title: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=300)]
    lines: list[AddedLineIn] = Field(min_length=1, max_length=50)
    # none: what the company's settings say for a new quote, unchanged for the others
    validity_days: int | None = Field(default=None, ge=1, le=365)
    vat_bp: int | None = Field(default=None, ge=0, le=10_000)  # 2000 = 20 %
    deposit_bp: int | None = Field(default=None, ge=0, le=10_000)  # 3000 = 30 %
    number: QuoteNumber | None = None  # the company's own number; "" goes back to the series
    global_price: bool = False
    dated_on: date | None = None  # the date of a quote imported (ADR-080); ignored otherwise

    def terms(self) -> dict[str, int]:
        """What the form says of the validity, the VAT and the deposit."""
        return self.model_dump(include={"validity_days", "vat_bp", "deposit_bp"}, exclude_none=True)

    @model_validator(mode="after")
    def _not_below_zero(self) -> "CrmQuoteIn":
        no_total_below_zero(self.lines)
        return self


class StageIn(BaseModel):
    stage: QuoteStage
    lost_reason: LostReason | None = None

    @model_validator(mode="after")
    def _reason(self) -> "StageIn":
        if self.stage == "lost" and self.lost_reason is None:
            raise ValueError("Indiquez pourquoi le devis est perdu.")
        if self.stage != "lost":
            self.lost_reason = None
        return self


class CrmQuoteOut(QuoteOut):
    client_id: uuid.UUID | None
    client_name: str | None
    site_id: uuid.UUID | None
    title: str | None
    stage: QuoteStage
    sent_at: datetime | None
    sent_to: str | None = None  # by e-mail, from Pilao
    decided_at: datetime | None
    lost_reason: LostReason | None
    issued_on: date | None
    valid_until: date | None
    flags: list[Literal["follow_up", "expiring", "expired"]]
    margin_bp: int | None  # None: a cost is missing, or the quote has a price file
    costs_missing: bool  # a line without cost price: the margin waits for it
    bid_id: uuid.UUID | None  # a consultation's quote: changed in its dossier
    contract_id: uuid.UUID | None
    by_assistant: bool = False  # drafted by the assistant: said while it is a draft (ADR-069)
    source_file_id: uuid.UUID | None = None  # the file of a quote imported (ADR-080)
    # its link and what the client answered (ADR-093): on its page, not in the lists
    client: ClientAnswerOut | None = None


class CrmQuoteStatsOut(BaseModel):
    pending_count: int  # sent, waiting for an answer
    pending_ht_cents: int
    accepted_year_ht_cents: int  # accepted this calendar year (Paris)
    success_rate_bp: int | None  # accepted ÷ (accepted + lost), last 12 months
    average_margin_bp: int | None  # accepted with their costs, last 12 months, weighted by total


class QuoteCopyIn(BaseModel):
    """« Copier » a quote of the CRM: a new draft, for the same client or another one."""

    client_id: uuid.UUID | None = None


class CrmQuotesOut(BaseModel):
    stats: CrmQuoteStatsOut
    items: list[CrmQuoteOut]


# ---------- maintenance contracts -----------------------------------------------------------

ContractStatus = Literal["active", "paused", "stopped"]
Billing = Literal["monthly", "quarterly", "yearly"]
Period = Literal["week", "month", "year"]


class ContractIn(BaseModel):
    """A maintenance contract: what is done, how often, for how much a year, for how long."""

    client_id: uuid.UUID
    site_id: uuid.UUID | None = None
    title: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=300)]
    frequency_count: int | None = Field(default=None, ge=1, le=1000)  # 2 …
    frequency_period: Period | None = None  # … per week
    frequency_note: Short | None = None  # « le lundi et le jeudi, avant 8 h »
    annual_price_cents: int = Field(ge=0, le=10**13)
    billing: Billing = "monthly"
    starts_on: date
    ends_on: date | None = None
    tacit_renewal: bool = True
    notice_days: int = Field(default=90, ge=0, le=365)
    status: ContractStatus = "active"
    number: QuoteNumber | None = None  # the company's own number; "" goes back to Pilao's
    notes: Long | None = None
    # its invoices (lot 3): at the end (« terme échu ») or the start of each period
    billing_timing: Literal["end", "start"] = "end"
    engagement_number: Short | None = None  # a public buyer's « numéro d'engagement »
    service_code: (
        Annotated[str, StringConstraints(strip_whitespace=True, max_length=100)] | None
    ) = None
    vat_bp: int = 2000

    @field_validator("frequency_note", "notes", "engagement_number", "service_code", mode="before")
    @classmethod
    def _blank(cls, value: object) -> object:
        return _blank_to_none(value)

    @field_validator("vat_bp")
    @classmethod
    def _vat_rate(cls, value: int) -> int:
        if value not in VAT_RATES:
            raise ValueError("Taux de TVA : 20, 10, 5,5, 2,1 ou 0 %.")
        return value

    @model_validator(mode="after")
    def _dates(self) -> "ContractIn":
        if self.ends_on is not None and self.ends_on < self.starts_on:
            raise ValueError("La fin du contrat est avant son début.")
        return self


class ContractOut(BaseModel):
    id: uuid.UUID
    number: str
    proposed_number: str
    client_id: uuid.UUID
    client_name: str
    site_id: uuid.UUID | None
    site_name: str | None
    title: str
    frequency_count: int | None
    frequency_period: Period | None
    frequency_note: str | None
    annual_price_cents: int
    billing: Billing
    starts_on: date
    ends_on: date | None
    tacit_renewal: bool
    notice_days: int
    status: ContractStatus
    notes: str | None
    every_weeks: int  # the rhythm (lot 2): every N weeks
    holidays: Literal["skip", "keep"]
    billing_timing: Literal["end", "start"]
    engagement_number: str | None
    service_code: str | None
    vat_bp: int
    term_end: date | None  # the end of the current term (a tacit renewal moves it)
    notice_deadline: date | None  # the last day to give notice
    flags: list[Literal["notice_soon", "renewal_soon"]]
    quote_id: uuid.UUID | None
    bid_id: uuid.UUID | None
    visits_year_done: int = 0  # the calendar year's visits, cancelled ones left out
    visits_year_planned: int = 0


class ContractStatsOut(BaseModel):
    active_count: int
    active_yearly_cents: int
    renewal_soon_count: int
    visits_month_done: int = 0  # the month's visits (Paris), cancelled ones left out
    visits_month_planned: int = 0
    late_count: int = 0  # contracts with an invoice past its due date


class ContractStatusIn(BaseModel):
    status: ContractStatus


class ContractsOut(BaseModel):
    stats: ContractStatsOut
    items: list[ContractOut]


# ---------- dashboard ---------------------------------------------------------------------


class DashboardCardsOut(BaseModel):
    pending_count: int  # quotes sent, waiting for an answer
    pending_ht_cents: int
    accepted_month_ht_cents: int  # accepted this calendar month (Paris)
    active_contracts: int
    active_yearly_cents: int
    success_rate_bp: int | None  # accepted ÷ (accepted + lost), last 12 months
    today_count: int = 0  # the day's visits (lot 2), not cancelled
    today_done: int = 0
    draft_ht_cents: int = 0  # lot 3: « À facturer », the drafts
    to_collect_ttc_cents: int = 0  # « À encaisser »
    late_ttc_cents: int = 0  # « dont en retard »
    collected_month_cents: int = 0  # « Encaissé ce mois »
    revenue_year_ht_cents: int = 0  # issued from the 1st of January to today
    revenue_last_year_same_day_ht_cents: int = 0  # the same span a year before


class TodoOut(BaseModel):
    kind: Literal[
        "quote_follow_up",
        "quote_expiring",
        "quote_accepted",  # by the client, from the link (ADR-093); until its page is opened
        "quote_refused",
        "quote_question",  # until « J'ai répondu »
        "client_request",  # of the marketplace (ADR-095), until it is answered
        "contract_notice",
        "won_without_contract",
        "visit_not_clocked",  # lot 2: still planned, in the last 7 days
        "visit_without_agent",  # lot 2: nobody on it, in the next 7 days
        "invoice_ready",  # lot 3: a draft prepared by the night
        "invoice_late",  # lot 3: a reminder is due
        "project_to_invoice",  # lot 3: a finished work with something left to invoice
        "stock_to_order",  # lot 4: articles under their alert (one line)
        "stock_to_count",  # lot 4: articles below zero (one line)
        "order_late",  # lot 4: an order past its expected day
        "missing_without_visit",  # lot 4: a missing with no planned visit to carry it
    ]
    id: uuid.UUID
    title: str
    detail: str
    href: str  # the screen where to act


class ProjectProgressOut(BaseModel):
    """« Chantiers en cours »: the real cost against the cost planned in its quote."""

    id: uuid.UUID
    title: str
    client_name: str
    cost_cents: int | None
    planned_cost_cents: int | None
    budget_bp: int | None  # real ÷ planned (10 000 = 100 %); None when either is missing


class CrmDashboardOut(BaseModel):
    cards: DashboardCardsOut
    todo: list[TodoOut]
    projects: list[ProjectProgressOut] = []
    empty: bool  # no client, quote or contract yet: the first steps are shown
