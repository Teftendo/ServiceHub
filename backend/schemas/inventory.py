"""Validated inventory commands; balance changes never use catalog edits."""

from typing import Annotated, Literal
from uuid import UUID

from pydantic import EmailStr, Field, StringConstraints, field_validator, model_validator

from backend.schemas.domain import Category, WriteModel

Money = Annotated[int, Field(ge=0, le=100000000, strict=True)]
ModelName = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]
Reason = Annotated[str, Field(min_length=3, max_length=500)]
MovementKind = Literal[
    "opening", "receipt", "reserve", "use", "release", "return", "write_off", "adjustment"
]


class SupplierInput(WriteModel):
    name: str = Field(min_length=2, max_length=120)
    contact_name: str = Field(default="", max_length=100)
    email: EmailStr | Literal[""] = ""
    phone: str = Field(default="", max_length=40)
    address: str = Field(default="", max_length=300)
    notes: str = Field(default="", max_length=2000)
    is_active: bool = True


class SupplierUpdate(SupplierInput):
    version: int = Field(ge=1, strict=True)


class PartInput(WriteModel):
    sku: str = Field(min_length=2, max_length=64, pattern=r"^[A-Za-z0-9][A-Za-z0-9._-]+$")
    name: str = Field(min_length=2, max_length=150)
    description: str = Field(default="", max_length=2000)
    category: Category
    compatible_models: list[ModelName] = Field(default_factory=list, max_length=50)
    purchase_price_cents: Money
    sale_price_cents: Money
    minimum_stock: int = Field(default=0, ge=0, le=1000000, strict=True)
    supplier_id: int | None = Field(default=None, gt=0, strict=True)
    is_active: bool = True

    @field_validator("sku")
    @classmethod
    def normalize_sku(cls, value):
        return value.upper()

    @field_validator("compatible_models")
    @classmethod
    def distinct_models(cls, values):
        return list(dict.fromkeys(values))


class PartCreate(PartInput):
    opening_quantity: int = Field(default=0, ge=0, le=1000000, strict=True)
    request_key: UUID


class PartUpdate(PartInput):
    version: int = Field(ge=1, strict=True)


class StockInput(WriteModel):
    request_key: UUID
    version: int = Field(ge=1, strict=True)
    kind: Literal["receipt", "write_off", "return", "adjustment"]
    quantity: int = Field(ge=-1000000, le=1000000, strict=True)
    reason: Reason
    supplier_id: int | None = Field(default=None, gt=0, strict=True)
    purchase_price_cents: Money | None = None

    @model_validator(mode="after")
    def valid_quantity(self):
        if self.quantity == 0 or (self.kind != "adjustment" and self.quantity < 1):
            raise ValueError("Use a positive quantity, or a nonzero signed adjustment.")
        if self.kind != "receipt" and (
            self.supplier_id is not None or self.purchase_price_cents is not None
        ):
            raise ValueError("Supplier and receipt cost apply only to incoming deliveries.")
        return self


class ReserveInput(WriteModel):
    request_key: UUID
    version: int = Field(ge=1, strict=True)
    part_id: int = Field(gt=0, strict=True)
    part_version: int = Field(ge=1, strict=True)
    quantity: int = Field(ge=1, le=10000, strict=True)


class RepairPartAction(WriteModel):
    request_key: UUID
    version: int = Field(ge=1, strict=True)
    action: Literal["use", "release", "return"]
    reason: Reason
