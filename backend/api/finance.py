"""Administrator-only finances, immutable payment ledger, invoices and exports."""

import csv
import io
import time
from collections import Counter, defaultdict
from datetime import UTC, datetime
from typing import Literal

from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import Response
from sqlalchemy import func, select
from sqlalchemy.orm import joinedload, selectinload

from backend.api.dependencies import DB, Admin
from backend.models import (
    Expense,
    ExpenseChange,
    Invoice,
    Payment,
    Repair,
    Service,
    WorkshopSettings,
)
from backend.repositories.repairs import get_repair
from backend.schemas.finance import (
    CorrectionInput,
    ExpenseInput,
    ExpenseUpdate,
    InvoiceInput,
    InvoiceUpdate,
    InvoiceVersion,
    LaborCostInput,
    PaymentInput,
    RefundInput,
)
from backend.services.finance import (
    add_payment,
    cancel_invoice,
    correct_payment,
    create_invoice,
    edit_invoice,
    expense_view,
    get_expense,
    get_invoice,
    invoice_for_repair,
    invoice_view,
    issue_invoice,
    paid_cents,
    payment_limit,
    payment_view,
    save_expense,
)
from backend.services.repairs import audit, record_change, touch

router = APIRouter(prefix="/finances", tags=["Finances"])


def period(start, end):
    now = int(time.time())
    start = start if start is not None else now - 90 * 86400
    end = end if end is not None else now + 1
    if end <= start or end - start > 5 * 366 * 86400:
        raise HTTPException(422, "Choose a valid period of at most five years.")
    return start, end


def expense_query(start=None, end=None, category=None, supplier_id=None, q=""):
    statement = select(Expense).options(joinedload(Expense.supplier), joinedload(Expense.actor))
    if start is not None:
        statement = statement.where(Expense.occurred_at >= start)
    if end is not None:
        statement = statement.where(Expense.occurred_at < end)
    if category:
        statement = statement.where(Expense.category == category)
    if supplier_id:
        statement = statement.where(Expense.supplier_id == supplier_id)
    if q:
        statement = statement.where(Expense.description.contains(q, autoescape=True))
    return statement


@router.get("/dashboard")
def dashboard(
    db: DB,
    auth: Admin,
    start: int | None = Query(default=None, ge=946684800),
    end: int | None = Query(default=None, le=4102444800),
):
    start, end = period(start, end)
    payments = db.scalars(
        select(Payment).where(Payment.created_at >= start, Payment.created_at < end)
    ).all()
    expenses = db.scalars(
        select(Expense).where(Expense.occurred_at >= start, Expense.occurred_at < end)
    ).all()
    invoices = db.scalars(
        select(Invoice).where(
            Invoice.state == "issued", Invoice.issued_at >= start, Invoice.issued_at < end
        )
    ).all()
    completed = db.scalars(
        select(Repair)
        .where(Repair.status == "completed", Repair.updated_at >= start, Repair.updated_at < end)
        .options(selectinload(Repair.parts))
    ).all()
    billed = {
        row.repair_id: row
        for row in db.scalars(
            select(Invoice).where(
                Invoice.state == "issued", Invoice.repair_id.in_([r.id for r in completed] or [-1])
            )
        )
    }
    costs = {
        r.id: sum(p.quantity * p.purchase_price_cents for p in r.parts if p.state == "used")
        + r.labor_cost_cents
        for r in completed
    }
    profit_rows = [
        {
            "repair_id": r.id,
            "reference": r.reference,
            "revenue_cents": billed[r.id].total_cents - billed[r.id].tax_cents,
            "cost_cents": costs[r.id],
            "gross_profit_cents": billed[r.id].total_cents - billed[r.id].tax_cents - costs[r.id],
        }
        for r in completed
        if r.id in billed
    ]
    months = defaultdict(lambda: {"income_cents": 0, "expense_cents": 0})
    for row in payments:
        months[datetime.fromtimestamp(row.created_at, UTC).strftime("%Y-%m")]["income_cents"] += (
            row.amount_cents
        )
    for row in expenses:
        months[datetime.fromtimestamp(row.occurred_at, UTC).strftime("%Y-%m")]["expense_cents"] += (
            row.amount_cents
        )
    categories = Counter()
    for row in expenses:
        categories[row.category] += row.amount_cents
    service_counts = db.execute(
        select(Service.name, func.count(Repair.id))
        .join(Repair, Repair.service_id == Service.id)
        .where(Repair.status == "completed", Repair.updated_at >= start, Repair.updated_at < end)
        .group_by(Service.id)
        .order_by(func.count(Repair.id).desc())
        .limit(5)
    ).all()
    outstanding = sum(max(0, row.total_cents - paid_cents(db, row.repair_id)) for row in invoices)
    received = sum(p.amount_cents for p in payments if p.amount_cents > 0)
    refunds = -sum(p.amount_cents for p in payments if p.amount_cents < 0)
    net_payments = sum(p.amount_cents for p in payments)
    spent = sum(e.amount_cents for e in expenses)
    return {
        "start": start,
        "end": end,
        "currency": db.get(WorkshopSettings, 1).currency,
        "received_cents": received,
        "refunds_cents": refunds,
        "net_payments_cents": net_payments,
        "expenses_cents": spent,
        "net_cash_flow_cents": net_payments - spent,
        "unpaid_invoices_cents": outstanding,
        "repair_cost_cents": sum(costs.values()),
        "gross_profit_cents": sum(r["gross_profit_cents"] for r in profit_rows),
        "gross_profit_basis": "issued invoices for completed repairs",
        "monthly": [{"month": month, **months[month]} for month in sorted(months)],
        "expense_categories": [
            {"category": key, "amount_cents": value} for key, value in sorted(categories.items())
        ],
        "top_services": [{"name": name, "completed": count} for name, count in service_counts],
        "repair_profitability": sorted(
            profit_rows, key=lambda item: item["gross_profit_cents"], reverse=True
        )[:20],
    }


@router.get("/payments")
def payments(
    db: DB,
    auth: Admin,
    repair_id: int | None = Query(default=None, gt=0),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=50),
):
    statement = select(Payment).options(joinedload(Payment.actor))
    if repair_id:
        statement = statement.where(Payment.repair_id == repair_id)
    total = db.scalar(select(func.count()).select_from(statement.order_by(None).subquery()))
    rows = db.scalars(
        statement.order_by(Payment.id.desc()).offset((page - 1) * page_size).limit(page_size)
    ).all()
    corrected = set(
        db.scalars(
            select(Payment.related_payment_id).where(
                Payment.kind == "correction_reversal",
                Payment.related_payment_id.in_([row.id for row in rows] or [-1]),
            )
        )
    )
    return {
        "items": [{**payment_view(p), "is_corrected": p.id in corrected} for p in rows],
        "total": total,
        "page": page,
        "page_size": page_size,
        "net_cents": paid_cents(db, repair_id) if repair_id else None,
    }


@router.post("/payments", status_code=201)
def receive(data: PaymentInput, db: DB, auth: Admin):
    return payment_view(add_payment(db, data, auth.user))


@router.post("/refunds", status_code=201)
def refund(data: RefundInput, db: DB, auth: Admin):
    return payment_view(add_payment(db, data, auth.user, refund=True))


@router.post("/payments/{payment_id}/correct")
def correct(payment_id: int, data: CorrectionInput, db: DB, auth: Admin):
    original = db.get(Payment, payment_id)
    if original is None:
        raise HTTPException(404, "Payment not found.")
    return payment_view(correct_payment(db, original, data, auth.user))


@router.get("/repairs/{repair_id}/balance")
def repair_balance(repair_id: int, db: DB, auth: Admin):
    repair = get_repair(db, repair_id, auth.user)
    invoice = invoice_for_repair(db, repair_id)
    due = (
        invoice.total_cents if invoice and invoice.state == "issued" else payment_limit(db, repair)
    )
    paid = paid_cents(db, repair_id)
    return {
        "repair_id": repair_id,
        "reference": repair.reference,
        "due_cents": due,
        "paid_cents": paid,
        "balance_cents": max(0, due - paid),
        "invoice_id": invoice.id if invoice else None,
        "currency": repair.currency,
    }


@router.patch("/repairs/{repair_id}/labor-cost")
def labor_cost(repair_id: int, data: LaborCostInput, db: DB, auth: Admin):
    repair = get_repair(db, repair_id, auth.user)
    if repair.version != data.version:
        raise HTTPException(409, "Repair changed. Reload it and try again.")
    if repair.labor_cost_cents != data.amount_cents:
        old = repair.labor_cost_cents
        repair.labor_cost_cents = data.amount_cents
        touch(repair)
        record_change(
            db,
            repair,
            auth.user,
            "repair.labor_cost_updated",
            {"before": old, "after": data.amount_cents},
        )
        audit(db, auth.user, "repair.labor_cost_updated", "repair", repair.id)
        db.commit()
    return {
        "repair_id": repair.id,
        "labor_cost_cents": repair.labor_cost_cents,
        "version": repair.version,
    }


@router.get("/expenses")
def expenses(
    db: DB,
    auth: Admin,
    q: str = Query(default="", max_length=100),
    category: Literal["parts_purchase", "rent", "equipment", "transport", "other"] | None = None,
    supplier_id: int | None = Query(default=None, gt=0),
    start: int | None = Query(default=None, ge=946684800),
    end: int | None = Query(default=None, le=4102444800),
    sort: Literal["newest", "oldest", "highest", "lowest"] = "newest",
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=50),
):
    if start is not None and end is not None:
        period(start, end)
    statement = expense_query(start, end, category, supplier_id, q.strip())
    total = db.scalar(select(func.count()).select_from(statement.order_by(None).subquery()))
    ordering = {
        "newest": Expense.occurred_at.desc(),
        "oldest": Expense.occurred_at,
        "highest": Expense.amount_cents.desc(),
        "lowest": Expense.amount_cents,
    }[sort]
    rows = db.scalars(
        statement.order_by(ordering, Expense.id.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()
    return {
        "items": [expense_view(r) for r in rows],
        "total": total,
        "page": page,
        "page_size": page_size,
    }


@router.post("/expenses", status_code=201)
def create_expense(data: ExpenseInput, db: DB, auth: Admin):
    return expense_view(save_expense(db, data, auth.user))


@router.get("/expenses/{expense_id}")
def expense_detail(expense_id: int, db: DB, auth: Admin):
    row = db.scalar(
        select(Expense)
        .where(Expense.id == expense_id)
        .options(
            joinedload(Expense.supplier),
            joinedload(Expense.actor),
            selectinload(Expense.changes).joinedload(ExpenseChange.actor),
        )
    )
    if row is None:
        raise HTTPException(404, "Expense not found.")
    return expense_view(row, history=True)


@router.patch("/expenses/{expense_id}")
def update_expense(expense_id: int, data: ExpenseUpdate, db: DB, auth: Admin):
    return expense_view(save_expense(db, data, auth.user, get_expense(db, expense_id)))


@router.get("/invoices")
def invoices(
    db: DB,
    auth: Admin,
    q: str = Query(default="", max_length=100),
    state: Literal["draft", "issued", "cancelled"] | None = None,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=50),
):
    statement = select(Invoice)
    if q.strip():
        statement = statement.join(Repair).where(
            Invoice.number.contains(q.strip(), autoescape=True)
            | Repair.reference.contains(q.strip(), autoescape=True)
        )
    if state:
        statement = statement.where(Invoice.state == state)
    total = db.scalar(select(func.count()).select_from(statement.order_by(None).subquery()))
    rows = db.scalars(
        statement.order_by(Invoice.id.desc()).offset((page - 1) * page_size).limit(page_size)
    ).all()
    return {
        "items": [invoice_view(db, r) for r in rows],
        "total": total,
        "page": page,
        "page_size": page_size,
    }


@router.post("/invoices", status_code=201)
def create_bill(data: InvoiceInput, db: DB, auth: Admin):
    return invoice_view(db, create_invoice(db, data, auth.user))


@router.get("/invoices/{invoice_id}")
def invoice_detail(invoice_id: int, db: DB, auth: Admin):
    return invoice_view(db, get_invoice(db, invoice_id))


@router.patch("/invoices/{invoice_id}")
def update_bill(invoice_id: int, data: InvoiceUpdate, db: DB, auth: Admin):
    return invoice_view(db, edit_invoice(db, get_invoice(db, invoice_id), data, auth.user))


@router.post("/invoices/{invoice_id}/refresh")
def refresh_bill(invoice_id: int, data: InvoiceVersion, db: DB, auth: Admin):
    return invoice_view(
        db, edit_invoice(db, get_invoice(db, invoice_id), data, auth.user, refresh=True)
    )


@router.post("/invoices/{invoice_id}/issue")
def issue_bill(invoice_id: int, data: InvoiceVersion, db: DB, auth: Admin):
    return invoice_view(db, issue_invoice(db, get_invoice(db, invoice_id), data.version, auth.user))


@router.post("/invoices/{invoice_id}/cancel")
def cancel_bill(invoice_id: int, data: InvoiceVersion, db: DB, auth: Admin):
    return invoice_view(
        db, cancel_invoice(db, get_invoice(db, invoice_id), data.version, auth.user)
    )


@router.get("/invoices/{invoice_id}/pdf")
def invoice_pdf(invoice_id: int, db: DB, auth: Admin):
    from backend.services.invoice_pdf import render_invoice_pdf

    row = get_invoice(db, invoice_id)
    output = render_invoice_pdf(invoice_view(db, row))
    return Response(
        output,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'attachment; filename="{row.number}.pdf"',
            "Cache-Control": "no-store",
        },
    )


def safe_csv(value):
    if isinstance(value, int):
        return value
    text = str(value if value is not None else "")
    if text.lstrip().startswith(("=", "+", "-", "@")) or text.startswith(("\t", "\r", "\n")):
        return "'" + text
    return text


@router.get("/export.csv")
def export_csv(
    db: DB,
    auth: Admin,
    kind: Literal["payments", "expenses", "invoices"],
    start: int | None = Query(default=None, ge=946684800),
    end: int | None = Query(default=None, le=4102444800),
):
    start, end = period(start, end)
    output = io.StringIO(newline="")
    writer = csv.writer(output)
    if kind == "payments":
        writer.writerow(["id", "date_utc", "repair_id", "type", "amount_cents", "method", "reason"])
        rows = db.scalars(
            select(Payment)
            .where(Payment.created_at >= start, Payment.created_at < end)
            .order_by(Payment.id)
        )
        for r in rows:
            writer.writerow(
                [
                    safe_csv(v)
                    for v in (
                        r.id,
                        datetime.fromtimestamp(r.created_at, UTC).isoformat(),
                        r.repair_id,
                        r.kind,
                        r.amount_cents,
                        r.method,
                        r.reason,
                    )
                ]
            )
    elif kind == "expenses":
        writer.writerow(
            [
                "id",
                "date_utc",
                "category",
                "amount_cents",
                "description",
                "supplier_id",
                "stock_receipt_id",
            ]
        )
        rows = db.scalars(
            select(Expense)
            .where(Expense.occurred_at >= start, Expense.occurred_at < end)
            .order_by(Expense.id)
        )
        for r in rows:
            writer.writerow(
                [
                    safe_csv(v)
                    for v in (
                        r.id,
                        datetime.fromtimestamp(r.occurred_at, UTC).isoformat(),
                        r.category,
                        r.amount_cents,
                        r.description,
                        r.supplier_id,
                        r.stock_movement_id,
                    )
                ]
            )
    else:
        writer.writerow(
            [
                "number",
                "created_utc",
                "issued_utc",
                "repair_id",
                "state",
                "total_cents",
                "paid_cents",
                "balance_cents",
            ]
        )
        rows = db.scalars(
            select(Invoice)
            .where(Invoice.created_at >= start, Invoice.created_at < end)
            .order_by(Invoice.id)
        )
        for r in rows:
            view = invoice_view(db, r)
            writer.writerow(
                [
                    safe_csv(v)
                    for v in (
                        r.number,
                        datetime.fromtimestamp(r.created_at, UTC).isoformat(),
                        datetime.fromtimestamp(r.issued_at, UTC).isoformat() if r.issued_at else "",
                        r.repair_id,
                        view["status"],
                        r.total_cents,
                        view["paid_cents"],
                        view["balance_cents"],
                    )
                ]
            )
    return Response(
        "\ufeff" + output.getvalue(),
        media_type="text/csv; charset=utf-8",
        headers={
            "Content-Disposition": f'attachment; filename="servicehub-{kind}.csv"',
            "Cache-Control": "no-store",
        },
    )
