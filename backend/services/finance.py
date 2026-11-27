"""Transactional finance rules; all writes run under SQLite BEGIN IMMEDIATE."""

import hashlib
import json
import secrets
import time
from decimal import ROUND_HALF_UP, Decimal
from uuid import UUID, uuid5

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from backend.models import (
    Expense,
    ExpenseChange,
    Invoice,
    Payment,
    StockMovement,
    Supplier,
    WorkshopSettings,
)
from backend.repositories.repairs import get_repair
from backend.services.repairs import audit, total_cents


def fingerprint(actor_id, operation, values):
    return hashlib.sha256(
        json.dumps([actor_id, operation, values], sort_keys=True, default=str).encode()
    ).hexdigest()


def existing_payment(db, key, digest):
    row = db.scalar(select(Payment).where(Payment.request_key == str(key)))
    if row and not secrets.compare_digest(row.request_fingerprint, digest):
        raise HTTPException(409, "This request key was already used for a different action.")
    return row


def get_invoice(db, invoice_id):
    row = db.get(Invoice, invoice_id)
    if row is None:
        raise HTTPException(404, "Invoice not found.")
    return row


def invoice_for_repair(db, repair_id):
    return db.scalar(
        select(Invoice)
        .where(Invoice.repair_id == repair_id, Invoice.state != "cancelled")
        .order_by(Invoice.id.desc())
    )


def get_expense(db, expense_id):
    row = db.get(Expense, expense_id)
    if row is None:
        raise HTTPException(404, "Expense not found.")
    return row


def paid_cents(db, repair_id):
    return int(
        db.scalar(
            select(func.coalesce(func.sum(Payment.amount_cents), 0)).where(
                Payment.repair_id == repair_id
            )
        )
    )


def payment_view(row):
    return {
        "id": row.id,
        "repair_id": row.repair_id,
        "kind": row.kind,
        "amount_cents": row.amount_cents,
        "method": row.method,
        "reason": row.reason,
        "related_payment_id": row.related_payment_id,
        "created_at": row.created_at,
        "actor": row.actor.name if row.actor else "System",
    }


def invoice_amounts(row):
    subtotal = sum(line["quantity"] * line["unit_price_cents"] for line in row.lines)
    if row.discount_cents > subtotal:
        raise HTTPException(422, "Discount exceeds the line subtotal.")
    taxable = subtotal - row.discount_cents
    tax = int(
        (Decimal(taxable) * Decimal(row.tax_rate_bps) / Decimal(10000)).quantize(
            Decimal("1"), rounding=ROUND_HALF_UP
        )
    )
    row.subtotal_cents = subtotal
    row.tax_cents = tax
    row.total_cents = taxable + tax


def snapshot(db, repair):
    settings = db.get(WorkshopSettings, 1)
    workshop = {
        "name": settings.name,
        "email": settings.email,
        "phone": settings.phone,
        "address": settings.address,
        "is_demo": settings.is_demo,
    }
    customer = {
        "name": repair.customer.name,
        "email": repair.customer.email,
        "phone": repair.customer.phone,
    }
    lines = [
        {
            "kind": "work",
            "description": item.description,
            "quantity": item.quantity,
            "unit_price_cents": item.unit_price_cents,
        }
        for item in repair.items
    ]
    lines += [
        {
            "kind": "part",
            "description": f"{part.name} ({part.sku})",
            "quantity": part.quantity,
            "unit_price_cents": part.sale_price_cents,
        }
        for part in repair.parts
        if part.state == "used"
    ]
    return workshop, customer, lines


def create_invoice(db, data, actor):
    repair = get_repair(db, data.repair_id, actor)
    if repair.status == "cancelled":
        raise HTTPException(409, "Cancelled repairs cannot be invoiced.")
    if invoice_for_repair(db, repair.id):
        raise HTTPException(409, "This repair already has an invoice.")
    workshop, customer, lines = snapshot(db, repair)
    if not lines:
        raise HTTPException(422, "Add work or use a part before invoicing.")
    row = Invoice(
        number="PENDING",
        repair_id=repair.id,
        state="draft",
        source_version=repair.version,
        workshop_snapshot=workshop,
        customer_snapshot=customer,
        lines=lines,
        currency=repair.currency,
        discount_cents=data.discount_cents,
        tax_rate_bps=data.tax_rate_bps,
        due_at=data.due_at,
    )
    invoice_amounts(row)
    db.add(row)
    db.flush()
    row.number = f"TSH-{time.gmtime(row.created_at).tm_year}-{row.id:06d}"
    audit(db, actor, "invoice.created", "invoice", row.id)
    db.commit()
    return row


def edit_invoice(db, row, data, actor, refresh=False):
    if row.state != "draft":
        raise HTTPException(409, "Issued or cancelled invoices cannot be edited.")
    if row.version != data.version:
        raise HTTPException(409, "Invoice changed. Reload it and try again.")
    if refresh:
        repair = get_repair(db, row.repair_id, actor)
        workshop, customer, lines = snapshot(db, repair)
        row.workshop_snapshot, row.customer_snapshot, row.lines = workshop, customer, lines
        row.source_version = repair.version
    else:
        row.discount_cents = data.discount_cents
        row.tax_rate_bps = data.tax_rate_bps
        row.due_at = data.due_at
    invoice_amounts(row)
    row.version += 1
    row.updated_at = int(time.time())
    audit(db, actor, "invoice.refreshed" if refresh else "invoice.draft_updated", "invoice", row.id)
    db.commit()
    return row


def issue_invoice(db, row, version, actor):
    if row.state != "draft" or row.version != version:
        raise HTTPException(409, "Invoice changed or is already issued.")
    repair = get_repair(db, row.repair_id, actor)
    if repair.status == "cancelled" or repair.version != row.source_version:
        raise HTTPException(409, "Repair changed. Refresh the draft before issuing.")
    if any(part.state == "reserved" for part in repair.parts):
        raise HTTPException(409, "Use or release reserved parts before issuing.")
    if row.due_at < int(time.time()):
        raise HTTPException(422, "Choose a due date in the future.")
    if paid_cents(db, repair.id) > row.total_cents:
        raise HTTPException(409, "Recorded payments exceed this invoice total.")
    row.state = "issued"
    row.issued_at = int(time.time())
    row.version += 1
    row.updated_at = row.issued_at
    audit(db, actor, "invoice.issued", "invoice", row.id)
    db.commit()
    return row


def cancel_invoice(db, row, version, actor):
    if row.state == "cancelled" or row.version != version:
        raise HTTPException(409, "Invoice changed or was already cancelled.")
    if paid_cents(db, row.repair_id):
        raise HTTPException(409, "Refund all payments before cancelling this invoice.")
    row.state = "cancelled"
    row.cancelled_at = int(time.time())
    row.version += 1
    row.updated_at = row.cancelled_at
    audit(db, actor, "invoice.cancelled", "invoice", row.id)
    db.commit()
    return row


def invoice_view(db, row):
    paid = paid_cents(db, row.repair_id)
    balance = max(0, row.total_cents - paid) if row.state != "cancelled" else 0
    if row.state != "issued":
        status = row.state
    elif balance == 0:
        status = "paid"
    elif row.due_at and row.due_at < int(time.time()):
        status = "overdue"
    elif paid:
        status = "partially_paid"
    else:
        status = "issued"
    return {
        field: getattr(row, field)
        for field in (
            "id",
            "number",
            "repair_id",
            "source_version",
            "workshop_snapshot",
            "customer_snapshot",
            "lines",
            "currency",
            "subtotal_cents",
            "discount_cents",
            "tax_rate_bps",
            "tax_cents",
            "total_cents",
            "issued_at",
            "due_at",
            "cancelled_at",
            "created_at",
            "updated_at",
            "version",
            "state",
        )
    } | {"status": status, "paid_cents": paid, "balance_cents": balance}


def assert_quote_open(db, repair_id):
    invoice = invoice_for_repair(db, repair_id)
    if invoice and invoice.state == "issued":
        raise HTTPException(409, "The issued invoice locks this repair's quoted items and parts.")


def payment_limit(db, repair):
    invoice = invoice_for_repair(db, repair.id)
    if invoice and invoice.state == "cancelled":
        raise HTTPException(409, "This invoice was cancelled.")
    return invoice.total_cents if invoice and invoice.state == "issued" else total_cents(repair)


def add_payment(db, data, actor, refund=False):
    values = data.model_dump(mode="json")
    digest = fingerprint(actor.id, "refund" if refund else "received", values)
    old = existing_payment(db, data.request_key, digest)
    if old:
        return old
    repair = get_repair(db, data.repair_id, actor)
    if not refund and repair.status == "cancelled":
        raise HTTPException(409, "Cancelled repairs cannot receive payments.")
    paid = paid_cents(db, repair.id)
    amount = -data.amount_cents if refund else data.amount_cents
    if paid + amount < 0:
        raise HTTPException(409, "Refund exceeds the net amount received.")
    if paid + amount > payment_limit(db, repair):
        raise HTTPException(409, "Payment exceeds the order balance.")
    row = Payment(
        repair_id=repair.id,
        kind="refund" if refund else "received",
        amount_cents=amount,
        method=data.method,
        reason=data.reason,
        actor_id=actor.id,
        request_key=str(data.request_key),
        request_fingerprint=digest,
    )
    db.add(row)
    db.flush()
    audit(db, actor, "payment.refunded" if refund else "payment.received", "payment", row.id)
    db.commit()
    return row


def correct_payment(db, original, data, actor):
    values = data.model_dump(mode="json")
    digest = fingerprint(actor.id, f"correct:{original.id}", values)
    old = existing_payment(db, data.request_key, digest)
    if old:
        return old
    if original.kind not in {"received", "correction_replacement"}:
        raise HTTPException(409, "Only received payments can be corrected.")
    prior = db.scalar(
        select(Payment.id).where(
            Payment.related_payment_id == original.id, Payment.kind == "correction_reversal"
        )
    )
    if prior:
        raise HTTPException(409, "This payment was already corrected.")
    repair = get_repair(db, original.repair_id, actor)
    paid = paid_cents(db, repair.id)
    if paid - original.amount_cents + data.amount_cents < 0:
        raise HTTPException(409, "Refunds already exceed this corrected payment.")
    if paid - original.amount_cents + data.amount_cents > payment_limit(db, repair):
        raise HTTPException(409, "Correction exceeds the order balance.")
    reversal = Payment(
        repair_id=repair.id,
        kind="correction_reversal",
        amount_cents=-original.amount_cents,
        method=original.method,
        reason=data.reason,
        related_payment_id=original.id,
        actor_id=actor.id,
        request_key=str(data.request_key),
        request_fingerprint=digest,
    )
    db.add(reversal)
    if data.amount_cents:
        db.add(
            Payment(
                repair_id=repair.id,
                kind="correction_replacement",
                amount_cents=data.amount_cents,
                method=data.method,
                reason=data.reason,
                related_payment_id=original.id,
                actor_id=actor.id,
                request_key=str(uuid5(UUID(str(data.request_key)), "replacement")),
                request_fingerprint=digest,
            )
        )
    db.flush()
    audit(db, actor, "payment.corrected", "payment", original.id)
    db.commit()
    return reversal


def expense_values(row):
    return {
        key: getattr(row, key)
        for key in (
            "category",
            "amount_cents",
            "description",
            "occurred_at",
            "supplier_id",
            "stock_movement_id",
        )
    }


def validate_expense_links(db, values, current_id=None):
    if values["supplier_id"] is not None and db.get(Supplier, values["supplier_id"]) is None:
        raise HTTPException(422, "Supplier not found.")
    movement_id = values["stock_movement_id"]
    if movement_id is not None:
        movement = db.get(StockMovement, movement_id)
        if movement is None or movement.kind != "receipt":
            raise HTTPException(422, "Choose a recorded stock receipt.")
        if values["supplier_id"] is not None and movement.supplier_id != values["supplier_id"]:
            raise HTTPException(422, "Supplier differs from the stock receipt.")
        existing = db.scalar(select(Expense.id).where(Expense.stock_movement_id == movement_id))
        if existing is not None and existing != current_id:
            raise HTTPException(409, "This receipt already has a linked expense.")


def save_expense(db, data, actor, row=None):
    values = data.model_dump(exclude={"version"})
    validate_expense_links(db, values, row.id if row else None)
    if row:
        if row.version != data.version:
            raise HTTPException(409, "Expense changed. Reload it and try again.")
        before = expense_values(row)
        if before == values:
            return row
        for key, value in values.items():
            setattr(row, key, value)
        row.version += 1
        row.updated_at = int(time.time())
    else:
        before = {}
        row = Expense(**values, actor_id=actor.id)
        db.add(row)
        db.flush()
    db.add(ExpenseChange(expense_id=row.id, actor_id=actor.id, before=before, after=values))
    audit(db, actor, "expense.updated" if before else "expense.created", "expense", row.id)
    try:
        db.commit()
    except IntegrityError as error:
        db.rollback()
        raise HTTPException(409, "This stock receipt already has a linked expense.") from error
    return row


def expense_view(row, history=False):
    result = {
        "id": row.id,
        **expense_values(row),
        "version": row.version,
        "supplier": row.supplier.name if row.supplier else None,
        "actor": row.actor.name if row.actor else "System",
        "created_at": row.created_at,
        "updated_at": row.updated_at,
    }
    if history:
        result["changes"] = [
            {
                "before": item.before,
                "after": item.after,
                "actor": item.actor.name if item.actor else "System",
                "created_at": item.created_at,
            }
            for item in row.changes
        ]
    return result
