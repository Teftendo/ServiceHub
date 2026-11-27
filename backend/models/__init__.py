"""All domain mappings are registered here for Alembic."""

from backend.models.domain import (
    AuditLog,
    Customer,
    LoginSession,
    RateLimit,
    Repair,
    RepairChange,
    RepairComment,
    RepairHistory,
    RepairItem,
    Service,
    User,
    WorkshopSettings,
)
from backend.models.finance import Expense, ExpenseChange, Invoice, Payment
from backend.models.inventory import Part, RepairPart, StockMovement, Supplier

__all__ = [
    "Expense",
    "ExpenseChange",
    "Invoice",
    "Payment",
    "Part",
    "RepairPart",
    "StockMovement",
    "Supplier",
    "AuditLog",
    "Customer",
    "LoginSession",
    "RateLimit",
    "Repair",
    "RepairChange",
    "RepairComment",
    "RepairHistory",
    "RepairItem",
    "Service",
    "User",
    "WorkshopSettings",
]
