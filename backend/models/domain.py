"""Persisted domain entities. All timestamps are UTC Unix seconds."""

import time
from typing import TYPE_CHECKING

from sqlalchemy import JSON, Boolean, CheckConstraint, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from backend.database import Base

if TYPE_CHECKING:
    from backend.models.inventory import RepairPart


def now() -> int:
    return int(time.time())


class User(Base):
    __tablename__ = "users"
    __table_args__ = (
        CheckConstraint("role IN ('admin', 'technician', 'viewer')", name="valid_role"),
    )
    id: Mapped[int] = mapped_column(primary_key=True)
    email: Mapped[str] = mapped_column(String(254), unique=True)
    name: Mapped[str] = mapped_column(String(100))
    password_hash: Mapped[str] = mapped_column(String(255))
    role: Mapped[str] = mapped_column(String(20))
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[int] = mapped_column(default=now)
    sessions: Mapped[list["LoginSession"]] = relationship(
        back_populates="user", cascade="all, delete-orphan"
    )
    assigned_repairs: Mapped[list["Repair"]] = relationship(back_populates="assignee")


class LoginSession(Base):
    __tablename__ = "sessions"
    token_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    csrf_token: Mapped[str] = mapped_column(String(64))
    created_at: Mapped[int] = mapped_column(default=now)
    expires_at: Mapped[int] = mapped_column(index=True)
    user: Mapped[User] = relationship(back_populates="sessions")


class Customer(Base):
    __tablename__ = "customers"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(100))
    email: Mapped[str] = mapped_column(String(254), index=True)
    phone: Mapped[str] = mapped_column(String(40), default="")
    created_at: Mapped[int] = mapped_column(default=now)
    updated_at: Mapped[int] = mapped_column(default=now, server_default="0")
    version: Mapped[int] = mapped_column(default=1, server_default="1")
    repairs: Mapped[list["Repair"]] = relationship(back_populates="customer")


class Service(Base):
    __tablename__ = "services"
    __table_args__ = (
        CheckConstraint("price_cents >= 0 AND price_cents <= 100000000", name="positive_price"),
        CheckConstraint(
            "duration_minutes >= 1 AND duration_minutes <= 10080", name="valid_duration"
        ),
    )
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(120), unique=True)
    category: Mapped[str] = mapped_column(String(30), index=True)
    description: Mapped[str] = mapped_column(String(600))
    price_cents: Mapped[int] = mapped_column(Integer)
    duration_minutes: Mapped[int] = mapped_column(Integer)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[int] = mapped_column(default=now)
    repairs: Mapped[list["Repair"]] = relationship(back_populates="service")


class Repair(Base):
    __tablename__ = "repairs"
    __table_args__ = (
        CheckConstraint(
            "status IN ('received','diagnosing','awaiting_approval','awaiting_parts',"
            "'in_progress','testing','ready','completed','cancelled')",
            name="valid_status",
        ),
    )
    id: Mapped[int] = mapped_column(primary_key=True)
    reference: Mapped[str] = mapped_column(String(24), unique=True)
    customer_id: Mapped[int] = mapped_column(
        ForeignKey("customers.id", ondelete="RESTRICT"), index=True
    )
    service_id: Mapped[int | None] = mapped_column(
        ForeignKey("services.id", ondelete="SET NULL"), index=True
    )
    assigned_to_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), index=True
    )
    device: Mapped[str] = mapped_column(String(150))
    category: Mapped[str] = mapped_column(String(30))
    issue: Mapped[str] = mapped_column(Text)
    internal_notes: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[str] = mapped_column(String(30), default="received", index=True)
    currency: Mapped[str] = mapped_column(String(3), default="EUR")
    labor_cost_cents: Mapped[int] = mapped_column(default=0, server_default="0")
    # Tracking links are opaque bearer capabilities; never include them in public lists.
    tracking_token: Mapped[str] = mapped_column(String(64), unique=True)
    request_key: Mapped[str | None] = mapped_column(String(36), unique=True)
    request_fingerprint: Mapped[str | None] = mapped_column(String(64))
    version: Mapped[int] = mapped_column(default=1)
    created_at: Mapped[int] = mapped_column(default=now, index=True)
    updated_at: Mapped[int] = mapped_column(default=now)
    customer: Mapped[Customer] = relationship(back_populates="repairs")
    service: Mapped[Service | None] = relationship(back_populates="repairs")
    assignee: Mapped[User | None] = relationship(back_populates="assigned_repairs")
    history: Mapped[list["RepairHistory"]] = relationship(
        back_populates="repair", cascade="all, delete-orphan", order_by="RepairHistory.id"
    )
    items: Mapped[list["RepairItem"]] = relationship(
        back_populates="repair", cascade="all, delete-orphan", order_by="RepairItem.id"
    )
    comments: Mapped[list["RepairComment"]] = relationship(
        back_populates="repair", cascade="all, delete-orphan", order_by="RepairComment.id"
    )
    changes: Mapped[list["RepairChange"]] = relationship(
        back_populates="repair", cascade="all, delete-orphan", order_by="RepairChange.id"
    )
    parts: Mapped[list["RepairPart"]] = relationship(
        back_populates="repair", order_by="RepairPart.id"
    )


class RepairComment(Base):
    __tablename__ = "repair_comments"
    __table_args__ = (
        CheckConstraint("visibility IN ('internal','public')", name="valid_visibility"),
    )
    id: Mapped[int] = mapped_column(primary_key=True)
    repair_id: Mapped[int] = mapped_column(ForeignKey("repairs.id", ondelete="CASCADE"), index=True)
    author_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    visibility: Mapped[str] = mapped_column(String(10))
    body: Mapped[str] = mapped_column(Text)
    created_at: Mapped[int] = mapped_column(default=now)
    repair: Mapped[Repair] = relationship(back_populates="comments")
    author: Mapped[User | None] = relationship()


class RepairChange(Base):
    __tablename__ = "repair_changes"
    id: Mapped[int] = mapped_column(primary_key=True)
    repair_id: Mapped[int] = mapped_column(ForeignKey("repairs.id", ondelete="CASCADE"), index=True)
    actor_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    kind: Mapped[str] = mapped_column(String(80))
    details: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[int] = mapped_column(default=now)
    repair: Mapped[Repair] = relationship(back_populates="changes")
    actor: Mapped[User | None] = relationship()


class RepairHistory(Base):
    __tablename__ = "repair_history"
    id: Mapped[int] = mapped_column(primary_key=True)
    repair_id: Mapped[int] = mapped_column(ForeignKey("repairs.id", ondelete="CASCADE"), index=True)
    actor_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    from_status: Mapped[str | None] = mapped_column(String(30))
    to_status: Mapped[str] = mapped_column(String(30))
    created_at: Mapped[int] = mapped_column(default=now)
    repair: Mapped[Repair] = relationship(back_populates="history")
    actor: Mapped[User | None] = relationship()


class RepairItem(Base):
    __tablename__ = "repair_items"
    __table_args__ = (
        CheckConstraint("quantity BETWEEN 1 AND 100", name="valid_quantity"),
        CheckConstraint("unit_price_cents BETWEEN 0 AND 100000000", name="positive_price"),
    )
    id: Mapped[int] = mapped_column(primary_key=True)
    repair_id: Mapped[int] = mapped_column(ForeignKey("repairs.id", ondelete="CASCADE"), index=True)
    description: Mapped[str] = mapped_column(String(150))
    quantity: Mapped[int] = mapped_column(default=1)
    unit_price_cents: Mapped[int] = mapped_column(Integer)
    repair: Mapped[Repair] = relationship(back_populates="items")


class AuditLog(Base):
    __tablename__ = "audit_logs"
    id: Mapped[int] = mapped_column(primary_key=True)
    actor_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), index=True
    )
    action: Mapped[str] = mapped_column(String(80))
    entity_type: Mapped[str] = mapped_column(String(30))
    entity_id: Mapped[int | None]
    created_at: Mapped[int] = mapped_column(default=now, index=True)
    actor: Mapped[User | None] = relationship()


class WorkshopSettings(Base):
    __tablename__ = "settings"
    __table_args__ = (CheckConstraint("id = 1", name="singleton"),)
    id: Mapped[int] = mapped_column(primary_key=True, default=1)
    name: Mapped[str] = mapped_column(String(100), default="Teftendo ServiceHub")
    tagline: Mapped[str] = mapped_column(String(180), default="Phone and computer repairs")
    email: Mapped[str] = mapped_column(String(254), default="")
    phone: Mapped[str] = mapped_column(String(40), default="")
    address: Mapped[str] = mapped_column(String(200), default="")
    opening_hours: Mapped[str] = mapped_column(String(150), default="")
    currency: Mapped[str] = mapped_column(String(3), default="EUR")
    is_demo: Mapped[bool] = mapped_column(Boolean, default=False)


class RateLimit(Base):
    __tablename__ = "rate_limits"
    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    count: Mapped[int] = mapped_column(default=1)
    expires_at: Mapped[int] = mapped_column(index=True)
