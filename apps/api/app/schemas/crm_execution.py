"""The CRM module, lot 2 (ADR-059): the team, the products, the rhythm, the projects, the visits
and the agent's page."""

import uuid
from datetime import date, datetime, time
from decimal import Decimal
from typing import Annotated, Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    field_validator,
    model_validator,
)

from app.domain.crm_schedule import VisitState
from app.schemas.crm import Long, _blank_to_none
from app.schemas.profile import NoiseDb, Ownership, Text

AgentName = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]
Small = Annotated[str, StringConstraints(strip_whitespace=True, max_length=120)]
Unit = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=30)]


ContractType = Literal["cdi", "cdd", "temp", "apprentice"]


# ---------- team ---------------------------------------------------------------------------


class AgentIn(BaseModel):
    name: AgentName
    phone: Annotated[str, StringConstraints(strip_whitespace=True, max_length=40)] | None = None
    qualification: Small | None = None
    contract_type: ContractType | None = None  # counted in the profile (ADR-099)
    hourly_cost_cents: Annotated[int, Field(ge=1, le=100_000)] | None = None

    @field_validator("phone", "qualification", "contract_type", mode="before")
    @classmethod
    def _empty(cls, value: object) -> object:
        return _blank_to_none(value)


class AgentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    phone: str | None
    qualification: str | None
    contract_type: ContractType | None
    hourly_cost_cents: int | None
    archived: bool
    has_link: bool
    link_created_at: datetime | None


class AgentLinkOut(BaseModel):
    """The agent's personal address: shown once, only its hash is kept."""

    url: str
    phone: str | None  # where the SMS goes


Quantity = Annotated[Decimal, Field(gt=0, max_digits=10, decimal_places=2)]
# lot 4 (ADR-061): a quantity at the depot (a count may be 0), a signed correction
StockQty = Annotated[Decimal, Field(ge=0, max_digits=10, decimal_places=2)]
SignedQty = Annotated[Decimal, Field(max_digits=10, decimal_places=2)]
ProductKind = Literal["product", "equipment"]


class ProductIn(BaseModel):
    name: AgentName
    unit: Unit
    cost_cents: Annotated[int, Field(ge=0, le=100_000_000)] = 0
    price_cents: Annotated[int, Field(ge=0, le=100_000_000)] | None = None  # lot 3: sale price
    # lot 4 (ADR-061): the stock
    kind: ProductKind = "product"
    supplier_id: uuid.UUID | None = None
    supplier_ref: (
        Annotated[str, StringConstraints(strip_whitespace=True, max_length=100)] | None
    ) = None
    storage: Annotated[str, StringConstraints(strip_whitespace=True, max_length=50)] | None = None
    alert_qty: StockQty | None = None
    reorder_qty: Quantity | None = None
    stock_qty: StockQty | None = None  # at creation only (a count); ignored on an update
    # what a buyer asks about it: the profile takes it from here (ADR-099)
    brand: Text | None = None
    model: Text | None = None
    usage: Text | None = None
    standard: Text | None = None
    sheet_file_id: uuid.UUID | None = None
    sheet_date: date | None = None
    category: Text | None = None
    noise_db: NoiseDb | None = None
    last_check_on: date | None = None
    ownership: Ownership | None = None

    @field_validator(
        "supplier_ref", "storage", "brand", "model", "usage", "standard", "sheet_file_id",
        "sheet_date", "category", "noise_db", "last_check_on", "ownership", mode="before",
    )  # fmt: skip
    @classmethod
    def _empty(cls, value: object) -> object:
        return _blank_to_none(value)

    @model_validator(mode="after")
    def _equipment(self) -> "ProductIn":
        if self.kind == "equipment":  # equipment comes back: no alert, nothing to reorder
            self.alert_qty = self.reorder_qty = None
        return self


class ProductOut(BaseModel):
    id: uuid.UUID
    name: str
    unit: str
    cost_cents: int
    price_cents: int | None
    archived: bool
    kind: ProductKind
    supplier_id: uuid.UUID | None
    supplier_name: str | None
    supplier_ref: str | None
    storage: str | None
    stock_qty: str
    alert_qty: str | None
    reorder_qty: str | None
    brand: str | None
    model: str | None
    usage: str | None
    standard: str | None
    sheet_file_id: uuid.UUID | None
    sheet_date: date | None
    category: str | None
    noise_db: int | None
    last_check_on: date | None
    ownership: Ownership | None


# ---------- rhythm and visits --------------------------------------------------------------

Minutes = Annotated[int, Field(ge=15, le=1440)]
AgentIds = Annotated[list[uuid.UUID], Field(max_length=10)]
HolidayMode = Literal["skip", "keep"]


def _unique(ids: list[uuid.UUID]) -> list[uuid.UUID]:
    return list(dict.fromkeys(ids))


class SlotIn(BaseModel):
    """One line of the rhythm: every <weekday> at <start_time>, for <duration_minutes>."""

    weekday: Annotated[int, Field(ge=0, le=6)]  # 0 = Monday
    start_time: time
    duration_minutes: Minutes
    agent_ids: AgentIds = []

    @field_validator("agent_ids")
    @classmethod
    def _once(cls, value: list[uuid.UUID]) -> list[uuid.UUID]:
        return _unique(value)


class ScheduleIn(BaseModel):
    every_weeks: Annotated[int, Field(ge=1, le=52)] = 1
    holidays: HolidayMode = "skip"
    slots: Annotated[list[SlotIn], Field(max_length=14)]


class SlotOut(BaseModel):
    id: uuid.UUID
    weekday: int
    start_time: time
    duration_minutes: int
    agent_ids: list[uuid.UUID]


class ScheduleOut(BaseModel):
    every_weeks: int
    holidays: HolidayMode
    slots: list[SlotOut]
    planned_minutes_per_month: int


class VisitIn(BaseModel):
    """A visit added or moved by hand."""

    day: date
    start_time: time
    duration_minutes: Minutes
    agent_ids: AgentIds = []
    office_note: Long | None = None

    @field_validator("office_note", mode="before")
    @classmethod
    def _empty(cls, value: object) -> object:
        return _blank_to_none(value)

    @field_validator("agent_ids")
    @classmethod
    def _once(cls, value: list[uuid.UUID]) -> list[uuid.UUID]:
        return _unique(value)


class VisitAgentOut(BaseModel):
    agent_id: uuid.UUID
    name: str
    arrived_at: datetime | None
    left_at: datetime | None
    corrected: bool


class VisitOut(BaseModel):
    id: uuid.UUID
    day: date
    start_time: time
    duration_minutes: int
    status: Literal["planned", "done", "cancelled"]
    state: VisitState
    contract_id: uuid.UUID | None
    project_id: uuid.UUID | None
    client_name: str
    title: str
    address: str | None
    agents: list[VisitAgentOut]
    office_note: str | None
    agent_note: str | None
    edited: bool
    worked_minutes: int


# ---------- projects -----------------------------------------------------------------------

ProjectStatus = Literal["planned", "in_progress", "done", "cancelled"]
ProjectFilter = Literal[ProjectStatus, "open"]  # open: planned or in progress


class ProjectIn(BaseModel):
    """A one-off work: for whom, where, what."""

    client_id: uuid.UUID
    site_id: uuid.UUID | None = None
    title: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=300)]
    notes: Long | None = None

    @field_validator("notes", mode="before")
    @classmethod
    def _empty(cls, value: object) -> object:
        return _blank_to_none(value)


class ProjectOut(BaseModel):
    id: uuid.UUID
    client_id: uuid.UUID
    client_name: str
    site_id: uuid.UUID | None
    site_name: str | None
    title: str
    notes: str | None
    status: ProjectStatus
    quote_id: uuid.UUID | None
    next_day: date | None  # its next date still planned
    worked_minutes: int
    visits: list[VisitOut]


class ProjectsOut(BaseModel):
    items: list[ProjectOut]


# ---------- the planning -------------------------------------------------------------------


class ClockIn(BaseModel):
    """The office corrects an agent's arrival and departure (UTC instants)."""

    arrived_at: datetime | None = None
    left_at: datetime | None = None

    @model_validator(mode="after")
    def _order(self) -> "ClockIn":
        if self.left_at is not None and self.arrived_at is None:
            raise ValueError("Un départ sans arrivée.")
        if (
            self.left_at is not None
            and self.arrived_at is not None
            and self.left_at < self.arrived_at
        ):
            raise ValueError("Le départ est avant l'arrivée.")
        return self


class UsageIn(BaseModel):
    product_id: uuid.UUID
    quantity: Quantity


class UsageOut(BaseModel):
    id: uuid.UUID
    product_id: uuid.UUID
    product_name: str
    unit: str
    quantity: str  # "2.5"
    agent_name: str | None  # None: noted by the office


class VisitDetailOut(VisitOut):
    usages: list[UsageOut]


class TodayOut(BaseModel):
    day: date
    visits: list[VisitOut]
    count: int  # not cancelled
    done: int
    in_progress: int
    late: int


# ---------- the agent's page (never a price, a cost, a phone or an e-mail) -----------------


class PressIn(BaseModel):
    """« J'arrive » / « Je pars »: the time of the press when it waited on the phone."""

    at: datetime | None = None


class AgentNoteIn(BaseModel):
    note: Annotated[str, StringConstraints(strip_whitespace=True, max_length=2000)] | None = None

    @field_validator("note", mode="before")
    @classmethod
    def _empty(cls, value: object) -> object:
        return _blank_to_none(value)


class AgentUsageOut(BaseModel):
    id: uuid.UUID
    product_name: str
    unit: str
    quantity: str


class AgentMissingOut(BaseModel):
    """« Il manque… » reported from this visit (lot 4): never a price."""

    id: uuid.UUID
    product_name: str
    unit: str
    quantity: str
    note: str | None
    loaded: bool


class AgentVisitOut(BaseModel):
    id: uuid.UUID
    day: date
    start_time: time
    end_time: time
    client_name: str
    title: str
    address: str | None
    colleagues: list[str]
    office_note: str | None
    my_arrived_at: datetime | None
    my_left_at: datetime | None
    agent_note: str | None
    usages: list[AgentUsageOut]  # the lines this agent noted
    can_arrive: bool
    can_leave: bool
    can_note: bool
    missing: list[AgentMissingOut] = []
    can_report: bool = False


class AgentDayOut(BaseModel):
    day: date
    visits: list[AgentVisitOut]


class AgentProductOut(BaseModel):
    id: uuid.UUID
    name: str
    unit: str
    kind: ProductKind  # lot 4: a machine is never noted as used


class AgentPickLineOut(BaseModel):
    """A line « à emporter » of the agent's day (lot 4): what, how much, for whom; no price."""

    product_id: uuid.UUID
    name: str
    unit: str
    kind: str
    storage: str | None
    quantity: str
    loaded: bool
    clients: list[str]
    missing: bool


class AgentPickDayOut(BaseModel):
    day: date
    lines: list[AgentPickLineOut]


class AgentLoadIn(BaseModel):
    day: date
    product_id: uuid.UUID
    loaded: bool


class MissingIn(BaseModel):
    product_id: uuid.UUID
    quantity: Quantity = Decimal(1)
    note: Annotated[str, StringConstraints(strip_whitespace=True, max_length=200)] | None = None

    @field_validator("note", mode="before")
    @classmethod
    def _empty(cls, value: object) -> object:
        return _blank_to_none(value)


class AgentPageOut(BaseModel):
    agent_name: str
    days: list[AgentDayOut]
    products: list[AgentProductOut]
    picks: list[AgentPickDayOut] = []  # today and tomorrow (lot 4)


# ---------- follow-up (hours and real margin; never on the agent's page) -------------------


class ContractFollowUpOut(BaseModel):
    planned_minutes_per_month: int
    worked_minutes_month: int  # this calendar month (Paris), today included
    worked_minutes_12m: int  # over the period below
    period_start: date  # the last 365 days, never before the start of the contract
    period_days: int  # up to yesterday
    revenue_cents: int  # yearly price × period ÷ 365
    cost_cents: int | None  # None: a cost is missing (never guessed)
    margin_bp: int | None
    costs_missing: bool
    quote_margin_bp: int | None  # the margin planned on the quote it comes from
    bid_hours: str | None  # the hours typed in the won dossier's price files


class ProjectFiguresOut(BaseModel):
    sold_minutes: int | None  # hour lines of its quote
    worked_minutes: int
    cost_cents: int | None
    amount_ht_cents: int | None
    margin_bp: int | None
    costs_missing: bool
    planned_cost_cents: int | None = None  # Σ quantity × cost of its quote's lines, no options
    budget_bp: int | None = None  # real cost ÷ planned cost (10 000 = 100 %)
    purchases_cents: int = 0  # lot 4: its orders' received lines × price, in cost_cents
