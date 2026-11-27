"""Optional fictional EUR finance records; never changes an existing finance ledger."""

import time
from uuid import uuid4

from sqlalchemy import func, select

from backend.core.config import Settings
from backend.database import Database
from backend.models import (
    Expense,
    ExpenseChange,
    Invoice,
    Payment,
    Repair,
    StockMovement,
    User,
    WorkshopSettings,
)
from backend.services.finance import invoice_amounts, snapshot
from backend.services.repairs import audit


def seed(db, commit=True):
    settings = db.get(WorkshopSettings, 1)
    if not settings.is_demo:
        raise ValueError("Finance demonstration data requires an explicitly seeded demo database.")
    if any(
        db.scalar(select(func.count()).select_from(model)) for model in (Invoice, Payment, Expense)
    ):
        return False
    actor = db.scalar(select(User).where(User.role == "admin"))
    repairs = db.scalars(
        select(Repair).where(Repair.status == "completed").order_by(Repair.id)
    ).all()
    if actor is None or not repairs:
        raise ValueError("Seed demo repairs before adding finance examples.")
    current = int(time.time())
    for index, repair in enumerate(repairs):
        workshop, customer, lines = snapshot(db, repair)
        issued = current - (index + 8) * 86400
        due = issued + (7 if index == 1 else 30) * 86400
        invoice = Invoice(
            number="PENDING",
            repair_id=repair.id,
            state="issued",
            source_version=repair.version,
            workshop_snapshot=workshop,
            customer_snapshot=customer,
            lines=lines,
            currency="EUR",
            discount_cents=500 if index == 0 else 0,
            tax_rate_bps=0,
            issued_at=issued,
            due_at=due,
            created_at=issued,
            updated_at=issued,
        )
        invoice_amounts(invoice)
        db.add(invoice)
        db.flush()
        invoice.number = f"TSH-{time.gmtime(issued).tm_year}-{invoice.id:06d}"
        if index == 0:
            amounts = [invoice.total_cents]
        elif index == 1:
            amounts = [min(2000, invoice.total_cents)]
        elif index == 2:
            amounts = [min(1000, invoice.total_cents), -min(200, invoice.total_cents)]
        else:
            amounts = []
        for offset, amount in enumerate(amounts):
            db.add(
                Payment(
                    repair_id=repair.id,
                    kind="received" if amount > 0 else "refund",
                    amount_cents=amount,
                    method=("card", "bank_transfer", "cash")[index % 3],
                    reason="Fictional demo transaction",
                    actor_id=actor.id,
                    request_key=str(uuid4()),
                    request_fingerprint="seed",
                    created_at=issued + (offset + 1) * 3600,
                )
            )
        if index < 3:
            repair.labor_cost_cents = (1800, 2400, 1600)[index]
    receipt = db.scalar(
        select(StockMovement)
        .where(StockMovement.kind == "receipt", StockMovement.supplier_id.is_not(None))
        .order_by(StockMovement.id)
    )
    examples = [
        (
            "parts_purchase",
            3500,
            "Fictional replacement components",
            receipt.supplier_id if receipt else None,
            receipt.id if receipt else None,
        ),
        ("rent", 75000, "Fictional workshop rent", None, None),
        ("equipment", 12900, "Bench tools for demo workshop", None, None),
        ("transport", 3200, "Local demo deliveries", None, None),
        ("other", 1800, "Packaging supplies", None, None),
    ]
    for index, (category, amount, description, supplier_id, movement_id) in enumerate(examples):
        occurred = current - (index + 2) * 86400
        expense = Expense(
            category=category,
            amount_cents=amount,
            description=description,
            supplier_id=supplier_id,
            stock_movement_id=movement_id,
            occurred_at=occurred,
            actor_id=actor.id,
            created_at=occurred,
            updated_at=occurred,
        )
        db.add(expense)
        db.flush()
        db.add(
            ExpenseChange(
                expense_id=expense.id,
                actor_id=actor.id,
                before={},
                after={
                    "category": category,
                    "amount_cents": amount,
                    "description": description,
                    "supplier_id": supplier_id,
                    "stock_movement_id": movement_id,
                    "occurred_at": occurred,
                },
                created_at=occurred,
            )
        )
    audit(db, actor, "demo.finance_seeded", "settings", 1)
    if commit:
        db.commit()
    return True


def run():
    database = Database(Settings().database_url)
    try:
        with database.session_factory() as db:
            db.connection(execution_options={"sqlite_begin_mode": "IMMEDIATE"})
            print(
                "Fictional finance records added."
                if seed(db)
                else "Finance records already exist; nothing changed."
            )
    finally:
        database.dispose()


if __name__ == "__main__":
    from backend.cli import migrate

    migrate()
    run()
