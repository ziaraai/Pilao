"""The CRM module, lot 4 (ADR-061): the stock, the suppliers and their orders, the lists
« à emporter »."""

import uuid
from datetime import datetime
from decimal import Decimal
from typing import Annotated

from pydantic import BaseModel, Field, StringConstraints, field_validator

from app.schemas.crm_execution import SignedQty, StockQty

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
