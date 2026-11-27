"""Financial records. Posted payments and issued invoices are append-only snapshots."""

from sqlalchemy import JSON, CheckConstraint, ForeignKey, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from backend.database import Base
from backend.models.domain import now


class Invoice(Base):
    __tablename__ = "invoices"
    __table_args__ = (
        CheckConstraint("state IN ('draft','issued','cancelled')", name="valid_state"),
        CheckConstraint(
            "subtotal_cents >= 0 AND discount_cents >= 0 AND tax_cents >= 0 AND total_cents >= 0",
            name="valid_amounts",
        ),
        CheckConstraint("tax_rate_bps BETWEEN 0 AND 10000", name="valid_tax_rate"),
    )
    id: Mapped[int] = mapped_column(primary_key=True)
    number: Mapped[str] = mapped_column(String(32), unique=True)
    repair_id: Mapped[int] = mapped_column(
        ForeignKey("repairs.id", ondelete="RESTRICT"), index=True
    )
    state: Mapped[str] = mapped_column(String(12), default="draft", index=True)
    source_version: Mapped[int]
    workshop_snapshot: Mapped[dict] = mapped_column(JSON)
    customer_snapshot: Mapped[dict] = mapped_column(JSON)
    lines: Mapped[list[dict]] = mapped_column(JSON)
    currency: Mapped[str] = mapped_column(String(3))
    subtotal_cents: Mapped[int]
    discount_cents: Mapped[int] = mapped_column(default=0)
    tax_rate_bps: Mapped[int] = mapped_column(default=0)
    tax_cents: Mapped[int] = mapped_column(default=0)
    total_cents: Mapped[int]
    issued_at: Mapped[int | None]
    due_at: Mapped[int | None]
    cancelled_at: Mapped[int | None]
    created_at: Mapped[int] = mapped_column(default=now)
    updated_at: Mapped[int] = mapped_column(default=now)
    version: Mapped[int] = mapped_column(default=1)
    repair = relationship("Repair")


class Payment(Base):
    __tablename__ = "payments"
    __table_args__ = (
        CheckConstraint(
            "kind IN ('received','refund','correction_reversal','correction_replacement')",
            name="valid_kind",
        ),
        CheckConstraint("method IN ('cash','card','bank_transfer')", name="valid_method"),
        CheckConstraint("amount_cents BETWEEN -100000000 AND 100000000", name="valid_amount"),
        CheckConstraint("amount_cents != 0", name="nonzero_amount"),
    )
    id: Mapped[int] = mapped_column(primary_key=True)
    repair_id: Mapped[int] = mapped_column(
        ForeignKey("repairs.id", ondelete="RESTRICT"), index=True
    )
    kind: Mapped[str] = mapped_column(String(24))
    amount_cents: Mapped[int]
    method: Mapped[str] = mapped_column(String(16))
    reason: Mapped[str] = mapped_column(String(500), default="")
    related_payment_id: Mapped[int | None] = mapped_column(
        ForeignKey("payments.id", ondelete="RESTRICT")
    )
    actor_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    request_key: Mapped[str] = mapped_column(String(36), unique=True)
    request_fingerprint: Mapped[str] = mapped_column(String(64))
    created_at: Mapped[int] = mapped_column(default=now, index=True)
    repair = relationship("Repair")
    actor = relationship("User")


class Expense(Base):
    __tablename__ = "expenses"
    __table_args__ = (
        CheckConstraint(
            "category IN ('parts_purchase','rent','equipment','transport','other')",
            name="valid_category",
        ),
        CheckConstraint("amount_cents BETWEEN 1 AND 100000000", name="valid_amount"),
    )
    id: Mapped[int] = mapped_column(primary_key=True)
    category: Mapped[str] = mapped_column(String(24), index=True)
    amount_cents: Mapped[int]
    description: Mapped[str] = mapped_column(String(500))
    supplier_id: Mapped[int | None] = mapped_column(
        ForeignKey("suppliers.id", ondelete="RESTRICT"), index=True
    )
    stock_movement_id: Mapped[int | None] = mapped_column(
        ForeignKey("stock_movements.id", ondelete="RESTRICT"), unique=True
    )
    occurred_at: Mapped[int] = mapped_column(index=True)
    actor_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[int] = mapped_column(default=now)
    updated_at: Mapped[int] = mapped_column(default=now)
    version: Mapped[int] = mapped_column(default=1)
    supplier = relationship("Supplier")
    stock_movement = relationship("StockMovement")
    actor = relationship("User")
    changes: Mapped[list["ExpenseChange"]] = relationship(
        back_populates="expense", order_by="ExpenseChange.id"
    )


class ExpenseChange(Base):
    __tablename__ = "expense_changes"
    id: Mapped[int] = mapped_column(primary_key=True)
    expense_id: Mapped[int] = mapped_column(
        ForeignKey("expenses.id", ondelete="RESTRICT"), index=True
    )
    actor_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    before: Mapped[dict] = mapped_column(JSON)
    after: Mapped[dict] = mapped_column(JSON)
    created_at: Mapped[int] = mapped_column(default=now)
    expense: Mapped[Expense] = relationship(back_populates="changes")
    actor = relationship("User")
