"""Strict write contracts; prices use integer minor currency units, never floats."""

from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, EmailStr, Field, StringConstraints, model_validator

Category = Literal["smartphone", "computer", "laptop", "console", "electronics"]
Role = Literal["admin", "technician", "viewer"]
Status = Literal[
    "received",
    "diagnosing",
    "awaiting_approval",
    "awaiting_parts",
    "in_progress",
    "testing",
    "ready",
    "completed",
    "cancelled",
]
ShortText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]
Password = Annotated[
    str, StringConstraints(strip_whitespace=False), Field(min_length=12, max_length=128)
]
LoginPassword = Annotated[
    str, StringConstraints(strip_whitespace=False), Field(min_length=1, max_length=128)
]


class WriteModel(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True, hide_input_in_errors=True)


class LoginInput(WriteModel):
    email: EmailStr
    password: LoginPassword


class PasswordInput(WriteModel):
    current_password: LoginPassword
    new_password: Password


class UserCreate(WriteModel):
    name: ShortText
    email: EmailStr
    role: Role
    password: Password


class UserUpdate(WriteModel):
    role: Role
    is_active: bool


class ServiceInput(WriteModel):
    name: str = Field(min_length=2, max_length=120)
    category: Category
    description: str = Field(min_length=5, max_length=600)
    price_cents: int = Field(ge=0, le=100000000, strict=True)
    duration_minutes: int = Field(ge=1, le=10080, strict=True)
    is_active: bool = True


class RequestInput(WriteModel):
    request_key: UUID
    name: ShortText
    email: EmailStr
    phone: str = Field(default="", max_length=40)
    category: Category
    device: str = Field(min_length=2, max_length=150)
    issue: str = Field(min_length=10, max_length=3000)
    service_id: int | None = Field(default=None, gt=0, strict=True)
    consent: Literal[True]


class StatusInput(WriteModel):
    status: Status
    version: int = Field(ge=1, strict=True)


class RepairUpdate(WriteModel):
    internal_notes: str = Field(max_length=3000)
    assigned_to_id: int | None = Field(default=None, gt=0, strict=True)
    version: int = Field(ge=1, strict=True)


class ItemInput(WriteModel):
    description: str = Field(min_length=2, max_length=150)
    quantity: int = Field(ge=1, le=100, strict=True)
    unit_price_cents: int = Field(ge=0, le=100000000, strict=True)
    version: int = Field(ge=1, strict=True)


class SettingsInput(WriteModel):
    name: ShortText
    tagline: str = Field(min_length=5, max_length=180)
    email: EmailStr | Literal[""]
    phone: str = Field(max_length=40)
    address: str = Field(max_length=200)
    opening_hours: str = Field(max_length=150)
    currency: Literal["EUR", "USD", "GBP"]
    is_demo: bool


class CustomerInput(WriteModel):
    name: ShortText
    email: EmailStr
    phone: str = Field(default="", max_length=40)


class CustomerUpdate(CustomerInput):
    version: int = Field(ge=1, strict=True)


class RepairCreate(WriteModel):
    request_key: UUID
    customer_id: int | None = Field(default=None, gt=0, strict=True)
    customer: CustomerInput | None = None
    category: Category
    device: str = Field(min_length=2, max_length=150)
    issue: str = Field(min_length=10, max_length=3000)
    service_id: int | None = Field(default=None, gt=0, strict=True)
    assigned_to_id: int | None = Field(default=None, gt=0, strict=True)
    internal_notes: str = Field(default="", max_length=3000)
    estimate_cents: int | None = Field(default=None, ge=0, le=100000000, strict=True)

    @model_validator(mode="after")
    def exactly_one_customer(self):
        if (self.customer_id is None) == (self.customer is None):
            raise ValueError("Choose an existing customer or provide a new customer's details.")
        return self


class RepairDetailsInput(WriteModel):
    customer_id: int = Field(gt=0, strict=True)
    category: Category
    device: str = Field(min_length=2, max_length=150)
    issue: str = Field(min_length=10, max_length=3000)
    service_id: int | None = Field(default=None, gt=0, strict=True)
    version: int = Field(ge=1, strict=True)


class CommentInput(WriteModel):
    visibility: Literal["internal", "public"]
    body: str = Field(min_length=1, max_length=2000)
    version: int = Field(ge=1, strict=True)


class VersionInput(WriteModel):
    version: int = Field(ge=1, strict=True)
