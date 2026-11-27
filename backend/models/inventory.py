"""Inventory balances, immutable movements and repair price snapshots."""

from typing import TYPE_CHECKING

from sqlalchemy import JSON, Boolean, CheckConstraint, ForeignKey, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from backend.database import Base
from backend.models.domain import now

if TYPE_CHECKING:
    from backend.models.domain import Repair, User


class Supplier(Base):
    __tablename__ = "suppliers"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(120))
    contact_name: Mapped[str] = mapped_column(String(100), default="")
    email: Mapped[str] = mapped_column(String(254), default="")
    phone: Mapped[str] = mapped_column(String(40), default="")
    address: Mapped[str] = mapped_column(String(300), default="")
    notes: Mapped[str] = mapped_column(Text, default="")
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    version: Mapped[int] = mapped_column(default=1)
    created_at: Mapped[int] = mapped_column(default=now)
    updated_at: Mapped[int] = mapped_column(default=now)


class Part(Base):
    __tablename__ = "parts"
    __table_args__ = (
        CheckConstraint("on_hand >= 0 AND on_hand <= 1000000000", name="valid_on_hand"),
        CheckConstraint("reserved >= 0 AND reserved <= on_hand", name="valid_reserved"),
        CheckConstraint("minimum_stock >= 0 AND minimum_stock <= 1000000", name="valid_minimum"),
        CheckConstraint("purchase_price_cents BETWEEN 0 AND 100000000", name="valid_purchase"),
        CheckConstraint("sale_price_cents BETWEEN 0 AND 100000000", name="valid_sale"),
    )
    id: Mapped[int] = mapped_column(primary_key=True)
    sku: Mapped[str] = mapped_column(String(64), unique=True)
    name: Mapped[str] = mapped_column(String(150))
    description: Mapped[str] = mapped_column(Text, default="")
    category: Mapped[str] = mapped_column(String(30), index=True)
    compatible_models: Mapped[list[str]] = mapped_column(JSON, default=list)
    supplier_id: Mapped[int | None] = mapped_column(
        ForeignKey("suppliers.id", ondelete="RESTRICT"), index=True
    )
    purchase_price_cents: Mapped[int] = mapped_column(default=0)
    sale_price_cents: Mapped[int] = mapped_column(default=0)
    on_hand: Mapped[int] = mapped_column(default=0)
    reserved: Mapped[int] = mapped_column(default=0)
    minimum_stock: Mapped[int] = mapped_column(default=0)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, index=True)
    version: Mapped[int] = mapped_column(default=1)
    created_at: Mapped[int] = mapped_column(default=now)
    updated_at: Mapped[int] = mapped_column(default=now)
    supplier: Mapped[Supplier | None] = relationship()


class RepairPart(Base):
    __tablename__ = "repair_parts"
    __table_args__ = (
        CheckConstraint("quantity BETWEEN 1 AND 10000", name="valid_quantity"),
        CheckConstraint("state IN ('reserved','used','released','returned')", name="valid_state"),
        CheckConstraint("purchase_price_cents BETWEEN 0 AND 100000000", name="valid_purchase"),
        CheckConstraint("sale_price_cents BETWEEN 0 AND 100000000", name="valid_sale"),
    )
    id: Mapped[int] = mapped_column(primary_key=True)
    repair_id: Mapped[int] = mapped_column(
        ForeignKey("repairs.id", ondelete="RESTRICT"), index=True
    )
    part_id: Mapped[int] = mapped_column(ForeignKey("parts.id", ondelete="RESTRICT"), index=True)
    sku: Mapped[str] = mapped_column(String(64))
    name: Mapped[str] = mapped_column(String(150))
    quantity: Mapped[int]
    state: Mapped[str] = mapped_column(String(20), default="reserved")
    purchase_price_cents: Mapped[int]
    sale_price_cents: Mapped[int]
    created_at: Mapped[int] = mapped_column(default=now)
    updated_at: Mapped[int] = mapped_column(default=now)
    repair: Mapped["Repair"] = relationship(back_populates="parts")
    part: Mapped[Part] = relationship()


class StockMovement(Base):
    __tablename__ = "stock_movements"
    __table_args__ = (
        CheckConstraint(
            "kind IN ('opening','receipt','reserve','use','release','return',"
            "'write_off','adjustment')",
            name="valid_kind",
        ),
        CheckConstraint("quantity >= 0 AND quantity <= 1000000", name="valid_quantity"),
        CheckConstraint(
            "on_hand_after >= 0 AND reserved_after >= 0 AND reserved_after <= on_hand_after",
            name="valid_balance",
        ),
    )
    id: Mapped[int] = mapped_column(primary_key=True)
    part_id: Mapped[int] = mapped_column(ForeignKey("parts.id", ondelete="RESTRICT"), index=True)
    repair_id: Mapped[int | None] = mapped_column(
        ForeignKey("repairs.id", ondelete="RESTRICT"), index=True
    )
    repair_part_id: Mapped[int | None] = mapped_column(
        ForeignKey("repair_parts.id", ondelete="RESTRICT"), index=True
    )
    supplier_id: Mapped[int | None] = mapped_column(
        ForeignKey("suppliers.id", ondelete="RESTRICT"), index=True
    )
    actor_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), index=True
    )
    kind: Mapped[str] = mapped_column(String(20), index=True)
    quantity: Mapped[int]
    delta_on_hand: Mapped[int]
    delta_reserved: Mapped[int]
    on_hand_after: Mapped[int]
    reserved_after: Mapped[int]
    sku: Mapped[str] = mapped_column(String(64))
    name: Mapped[str] = mapped_column(String(150))
    purchase_price_cents: Mapped[int]
    sale_price_cents: Mapped[int]
    reason: Mapped[str] = mapped_column(String(500))
    request_key: Mapped[str] = mapped_column(String(36), unique=True)
    request_fingerprint: Mapped[str] = mapped_column(String(64))
    created_at: Mapped[int] = mapped_column(default=now, index=True)
    actor: Mapped["User | None"] = relationship()
    supplier: Mapped[Supplier | None] = relationship()
    repair: Mapped["Repair | None"] = relationship()
