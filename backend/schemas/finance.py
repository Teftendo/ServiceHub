"""Strict financial input; the server derives every total and balance."""

from typing import Annotated, Literal
from uuid import UUID

from pydantic import Field, model_validator

from backend.schemas.domain import WriteModel

Amount = Annotated[int, Field(ge=1, le=100000000, strict=True)]
Money = Annotated[int, Field(ge=0, le=100000000, strict=True)]
Method = Literal["cash", "card", "bank_transfer"]
Category = Literal["parts_purchase", "rent", "equipment", "transport", "other"]


class PaymentInput(WriteModel):
    request_key: UUID
    repair_id: int = Field(gt=0, strict=True)
    amount_cents: Amount
    method: Method
    reason: str = Field(default="", max_length=500)


class RefundInput(WriteModel):
    request_key: UUID
    repair_id: int = Field(gt=0, strict=True)
    amount_cents: Amount
    method: Method
    reason: str = Field(min_length=3, max_length=500)


class CorrectionInput(WriteModel):
    request_key: UUID
    amount_cents: Money
    method: Method
    reason: str = Field(min_length=3, max_length=500)


class ExpenseInput(WriteModel):
    category: Category
    amount_cents: Amount
    description: str = Field(min_length=3, max_length=500)
    occurred_at: int = Field(ge=946684800, le=4102444800, strict=True)
    supplier_id: int | None = Field(default=None, gt=0, strict=True)
    stock_movement_id: int | None = Field(default=None, gt=0, strict=True)

    @model_validator(mode="after")
    def valid_stock_link(self):
        if self.stock_movement_id is not None and self.category != "parts_purchase":
            raise ValueError("Only parts purchases may link to a stock receipt.")
        return self


class ExpenseUpdate(ExpenseInput):
    version: int = Field(ge=1, strict=True)


class InvoiceInput(WriteModel):
    repair_id: int = Field(gt=0, strict=True)
    discount_cents: Money = 0
    tax_rate_bps: int = Field(default=0, ge=0, le=10000, strict=True)
    due_at: int = Field(ge=946684800, le=4102444800, strict=True)


class InvoiceUpdate(WriteModel):
    version: int = Field(ge=1, strict=True)
    discount_cents: Money
    tax_rate_bps: int = Field(ge=0, le=10000, strict=True)
    due_at: int = Field(ge=946684800, le=4102444800, strict=True)


class InvoiceVersion(WriteModel):
    version: int = Field(ge=1, strict=True)


class LaborCostInput(WriteModel):
    amount_cents: Money
    version: int = Field(ge=1, strict=True)
