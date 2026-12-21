"""The CRM module, lot 4 (ADR-061): the stock, the suppliers and their orders, the lists
« à emporter »."""

import uuid
from datetime import date, datetime, time
from decimal import Decimal
from typing import Annotated, Literal

from pydantic import BaseModel, EmailStr, Field, StringConstraints, field_validator

from app.schemas.crm_execution import (
    AgentName,
    ProductOut,
    Quantity,
    SignedQty,
    StockQty,
    Unit,
)

Reason = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
Note = Annotated[str, StringConstraints(strip_whitespace=True, max_length=200)]


# ---------- stock ---------------------------------------------------------------------------


class CountIn(BaseModel):
    quantity: StockQty
    note: Note | None = None


class CountLineIn(BaseModel):
    product_id: uuid.UUID
    quantity: StockQty


class InventoryIn(BaseModel):
    counts: Annotated[list[CountLineIn], Field(max_length=500)]


class InventoryOut(BaseModel):
    changed: int


class AdjustIn(BaseModel):
    quantity: SignedQty
    note: Reason

    @field_validator("quantity")
    @classmethod
    def _not_zero(cls, value: Decimal) -> Decimal:
        if value == 0:
            raise ValueError("La quantité ne peut pas être nulle.")
        return value


class MoveOut(BaseModel):
    id: uuid.UUID
    created_at: datetime
    kind: str
    quantity: str
    what: str
    who: str | None


class MovesOut(BaseModel):
    items: list[MoveOut]
    more: bool


# ---------- suppliers -----------------------------------------------------------------------

ShortText = Annotated[str, StringConstraints(strip_whitespace=True, max_length=120)]
Phone = Annotated[str, StringConstraints(strip_whitespace=True, max_length=40)]
LongNote = Annotated[str, StringConstraints(strip_whitespace=True, max_length=2000)]


class SupplierIn(BaseModel):
    name: AgentName
    contact_name: ShortText | None = None
    email: EmailStr | None = None
    phone: Phone | None = None
    delay_days: Annotated[int, Field(ge=0, le=365)] | None = None
    note: LongNote | None = None

    @field_validator("contact_name", "email", "phone", "note", mode="before")
    @classmethod
    def _blank_is_none(cls, value: object) -> object:
        return None if isinstance(value, str) and not value.strip() else value


class SupplierOut(BaseModel):
    id: uuid.UUID
    name: str
    contact_name: str | None
    email: str | None
    phone: str | None
    delay_days: int | None
    note: str | None
    archived: bool
    orders: int


# ---------- orders --------------------------------------------------------------------------

Destination = Literal["depot", "project"]
Cents = Annotated[int, Field(ge=0, le=100_000_000)]


class OrderNewIn(BaseModel):
    supplier_id: uuid.UUID
    destination: Destination = "depot"
    project_id: uuid.UUID | None = None


class OrderLineIn(BaseModel):
    product_id: uuid.UUID | None = None
    label: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=300)]
    supplier_ref: (
        Annotated[str, StringConstraints(strip_whitespace=True, max_length=100)] | None
    ) = None
    unit: Unit
    quantity: Quantity
    unit_cost_cents: Cents

    @field_validator("supplier_ref", mode="before")
    @classmethod
    def _blank_is_none(cls, value: object) -> object:
        return None if isinstance(value, str) and not value.strip() else value


class OrderIn(BaseModel):
    supplier_id: uuid.UUID
    destination: Destination = "depot"
    project_id: uuid.UUID | None = None
    delivery_address: (
        Annotated[str, StringConstraints(strip_whitespace=True, max_length=500)] | None
    ) = None
    expected_on: date | None = None
    note: LongNote | None = None
    lines: Annotated[list[OrderLineIn], Field(max_length=100)] = []

    @field_validator("delivery_address", "note", mode="before")
    @classmethod
    def _blank_is_none(cls, value: object) -> object:
        return None if isinstance(value, str) and not value.strip() else value


class OrderTermsIn(BaseModel):
    expected_on: date | None = None
    note: LongNote | None = None

    @field_validator("note", mode="before")
    @classmethod
    def _blank_is_none(cls, value: object) -> object:
        return None if isinstance(value, str) and not value.strip() else value


class OrderSupplierOut(BaseModel):
    id: uuid.UUID
    name: str
    email: str | None


class OrderProjectOut(BaseModel):
    id: uuid.UUID
    title: str


class OrderLineOut(BaseModel):
    id: uuid.UUID
    product_id: uuid.UUID | None
    label: str
    supplier_ref: str | None
    unit: str
    quantity: str
    unit_cost_cents: int
    received_qty: str
    total_cents: int
    product_cost_cents: int | None  # the article's cost now (a new price proposes an update)


class OrderOut(BaseModel):
    id: uuid.UUID
    number: str | None
    status: str
    late: bool
    supplier: OrderSupplierOut
    destination: str
    project: OrderProjectOut | None
    ordered_on: date | None
    expected_on: date | None
    delivery_address: str | None
    note: str | None
    closed_short: bool
    sent_at: datetime | None
    sent_to: str | None
    sent_how: str | None
    file_status: str
    file_error: str | None
    total_ht_cents: int
    lines: list[OrderLineOut]
    lines_received: int
    created_at: datetime


# ---------- reception -----------------------------------------------------------------------


class ReceiveLineIn(BaseModel):
    line_id: uuid.UUID
    quantity: Quantity


class ReceiveIn(BaseModel):
    lines: Annotated[list[ReceiveLineIn], Field(min_length=1, max_length=100)]
    update_cost_line_ids: Annotated[list[uuid.UUID], Field(max_length=100)] = []


class ReceivedIn(BaseModel):
    received_qty: StockQty


# ---------- lists « à emporter » ------------------------------------------------------------

Rhythm = Literal["each", "week", "month"]


class PickItemIn(BaseModel):
    product_id: uuid.UUID
    quantity: Quantity
    rhythm: Rhythm = "each"


class PickItemsIn(BaseModel):
    items: Annotated[list[PickItemIn], Field(max_length=50)]


class PickItemOut(BaseModel):
    id: uuid.UUID
    product_id: uuid.UUID
    product_name: str
    unit: str
    kind: str
    quantity: str
    rhythm: str


class ExtraIn(BaseModel):
    product_id: uuid.UUID
    quantity: Quantity = Decimal(1)
    note: Note | None = None

    @field_validator("note", mode="before")
    @classmethod
    def _blank_is_none(cls, value: object) -> object:
        return None if isinstance(value, str) and not value.strip() else value


class GiveBackIn(BaseModel):
    quantity: Quantity


class VisitPickOut(BaseModel):
    product_id: uuid.UUID
    product_name: str
    unit: str
    kind: str
    storage: str | None
    quantity: str
    sources: list[str]  # « item » (the list), « added » (the office), « missing » (an agent)
    added_ids: list[uuid.UUID]
    notes: list[str]
    loaded_qty: str | None
    loaded_by: str | None
    returned_qty: str


class PickPartOut(BaseModel):
    visit_id: uuid.UUID
    client_name: str
    start_time: time
    quantity: str


class PickLineOut(BaseModel):
    product_id: uuid.UUID
    name: str
    unit: str
    kind: str
    storage: str | None
    quantity: str
    loaded: bool
    parts: list[PickPartOut]
    missing: bool


class PickVisitOut(BaseModel):
    id: uuid.UUID
    start_time: time
    client_name: str
    title: str


class PickListOut(BaseModel):
    agent_id: uuid.UUID | None
    agent_name: str
    visits: list[PickVisitOut]
    lines: list[PickLineOut]
    loaded: int
    total: int


class PickDayCountOut(BaseModel):
    day: date
    to_load: int


class PickDayOut(BaseModel):
    day: date
    week: list[PickDayCountOut]
    lists: list[PickListOut]


class DayLoadIn(BaseModel):
    day: date
    agent_id: uuid.UUID | None = None
    product_id: uuid.UUID
    loaded: bool


# ---------- the stock page, orders prepared -------------------------------------------------

StockFilter = Literal["all", "order", "count", "equipment", "archived"]


class StockRowOut(BaseModel):
    product: ProductOut
    need: str
    on_order: str
    state: Literal["ok", "to_order", "to_count"]
    suggested: str | None


class StockOut(BaseModel):
    rows: list[StockRowOut]
    articles: int
    to_order: int
    to_count: int


class PreparedOut(BaseModel):
    orders: list[OrderOut]
    without_supplier: list[str]
