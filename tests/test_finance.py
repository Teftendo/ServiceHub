"""Financial arithmetic, immutable snapshots, permissions and transaction rules."""

import csv
import io
import time
from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

from sqlalchemy import func, select

from backend.models import Expense, Invoice, Payment, Repair, RepairPart, StockMovement
from scripts.seed_finance import seed as seed_finance


def invoice_payload(repair_id=1, discount=0, rate=0):
    return {
        "repair_id": repair_id,
        "discount_cents": discount,
        "tax_rate_bps": rate,
        "due_at": int(time.time()) + 30 * 86400,
    }


def pay_payload(repair_id=1, amount=1000, method="card"):
    return {
        "request_key": str(uuid4()),
        "repair_id": repair_id,
        "amount_cents": amount,
        "method": method,
        "reason": "Test payment",
    }


def test_public_request_reaches_completed_and_fully_paid_invoice(admin, request_data):
    intake = admin.post("/api/v1/public/requests", json=request_data)
    assert intake.status_code == 201, intake.text
    reference = intake.json()["reference"]
    repair = admin.get(f"/api/v1/repairs?q={reference}").json()["items"][0]

    quoted = admin.post(
        f"/api/v1/repairs/{repair['id']}/items",
        json={
            "version": repair["version"],
            "description": "Display replacement and testing",
            "quantity": 1,
            "unit_price_cents": 12900,
        },
    )
    assert quoted.status_code == 201, quoted.text
    repair = quoted.json()

    for status in (
        "diagnosing",
        "awaiting_approval",
        "in_progress",
        "testing",
        "ready",
        "completed",
    ):
        changed = admin.patch(
            f"/api/v1/repairs/{repair['id']}/status",
            json={"status": status, "version": repair["version"]},
        )
        assert changed.status_code == 200, changed.text
        repair = changed.json()

    invoice = admin.post("/api/v1/finances/invoices", json=invoice_payload(repair_id=repair["id"]))
    assert invoice.status_code == 201, invoice.text
    invoice = invoice.json()
    issued = admin.post(
        f"/api/v1/finances/invoices/{invoice['id']}/issue",
        json={"version": invoice["version"]},
    )
    assert issued.status_code == 200, issued.text
    issued = issued.json()

    payment = admin.post(
        "/api/v1/finances/payments",
        json=pay_payload(repair_id=repair["id"], amount=issued["total_cents"]),
    )
    assert payment.status_code == 201, payment.text
    balance = admin.get(f"/api/v1/finances/repairs/{repair['id']}/balance").json()
    assert balance["paid_cents"] == issued["total_cents"]
    assert balance["balance_cents"] == 0
    assert admin.get(f"/api/v1/finances/invoices/{invoice['id']}").json()["status"] == "paid"

    token = intake.json()["tracking_path"].split("#", 1)[1]
    tracking = admin.get("/api/v1/public/track", headers={"X-Tracking-Token": token})
    assert tracking.status_code == 200
    assert tracking.json()["status"] == "completed"
    assert "paid_cents" not in tracking.json() and "invoice" not in tracking.text.lower()


def test_invoice_tax_discount_snapshot_pdf_and_lock(admin, app):
    response = admin.post(
        "/api/v1/finances/invoices", json=invoice_payload(discount=1000, rate=1750)
    )
    assert response.status_code == 201, response.text
    row = response.json()
    assert row["subtotal_cents"] == 8900
    assert row["tax_cents"] == 1383
    assert row["total_cents"] == 9283
    assert row["number"].startswith("TSH-")
    invoice_id = row["id"]
    assert (
        admin.post(
            f"/api/v1/finances/invoices/{invoice_id}/issue", json={"version": row["version"]}
        ).json()["status"]
        == "issued"
    )
    with app.state.database.session_factory() as db:
        repair = db.get(Repair, 1)
        repair.customer.name = "Changed customer"
        repair.items[0].unit_price_cents = 1
        db.commit()
    persisted = admin.get(f"/api/v1/finances/invoices/{invoice_id}").json()
    assert persisted["customer_snapshot"]["name"] == row["customer_snapshot"]["name"]
    assert persisted["total_cents"] == 9283
    assert (
        admin.patch(
            f"/api/v1/finances/invoices/{invoice_id}",
            json={"version": 2, "discount_cents": 0, "tax_rate_bps": 0, "due_at": row["due_at"]},
        ).status_code
        == 409
    )
    pdf = admin.get(f"/api/v1/finances/invoices/{invoice_id}/pdf")
    assert pdf.status_code == 200 and pdf.content.startswith(b"%PDF-")
    assert "attachment" in pdf.headers["content-disposition"]
    assert b"PORTFOLIO DEMO" in pdf.content or len(pdf.content) > 1000


def test_draft_refresh_and_stale_repair(admin):
    row = admin.post("/api/v1/finances/invoices", json=invoice_payload()).json()
    repair = admin.get("/api/v1/repairs/1").json()
    assert repair["quote_locked"] is False
    assert (
        admin.post(
            "/api/v1/repairs/1/comments",
            json={
                "version": repair["version"],
                "visibility": "internal",
                "body": "Updated after draft",
            },
        ).status_code
        == 201
    )
    assert (
        admin.post(
            f"/api/v1/finances/invoices/{row['id']}/issue", json={"version": row["version"]}
        ).status_code
        == 409
    )
    refreshed = admin.post(
        f"/api/v1/finances/invoices/{row['id']}/refresh", json={"version": row["version"]}
    ).json()
    assert refreshed["version"] == row["version"] + 1
    assert (
        admin.post(
            f"/api/v1/finances/invoices/{row['id']}/issue", json={"version": refreshed["version"]}
        ).status_code
        == 200
    )


def test_issued_invoice_locks_new_quote_lines_and_parts(admin):
    row = admin.post("/api/v1/finances/invoices", json=invoice_payload()).json()
    assert (
        admin.post(f"/api/v1/finances/invoices/{row['id']}/issue", json={"version": 1}).status_code
        == 200
    )
    repair = admin.get("/api/v1/repairs/1").json()
    assert repair["quote_locked"] is True
    assert (
        admin.post(
            "/api/v1/repairs/1/items",
            json={
                "version": repair["version"],
                "description": "Extra work",
                "quantity": 1,
                "unit_price_cents": 100,
            },
        ).status_code
        == 409
    )
    part = admin.get("/api/v1/inventory/parts?page_size=50").json()["items"][0]
    assert (
        admin.post(
            "/api/v1/repairs/1/parts",
            json={
                "request_key": str(uuid4()),
                "version": repair["version"],
                "part_id": part["id"],
                "part_version": part["version"],
                "quantity": 1,
            },
        ).status_code
        == 409
    )


def test_issued_invoice_blocks_return_of_a_used_part(admin):
    repair = admin.get("/api/v1/repairs/1").json()
    part = next(
        row
        for row in admin.get("/api/v1/inventory/parts?page_size=50").json()["items"]
        if row["available"] > 0
    )
    reserved = admin.post(
        "/api/v1/repairs/1/parts",
        json={
            "request_key": str(uuid4()),
            "version": repair["version"],
            "part_id": part["id"],
            "part_version": part["version"],
            "quantity": 1,
        },
    )
    assert reserved.status_code == 201, reserved.text
    repair = reserved.json()
    allocation_id = repair["parts"][-1]["id"]
    used = admin.post(
        f"/api/v1/repairs/1/parts/{allocation_id}/actions",
        json={
            "request_key": str(uuid4()),
            "version": repair["version"],
            "action": "use",
            "reason": "Installed in the fictional repair",
        },
    )
    assert used.status_code == 200, used.text
    repair = used.json()
    invoice = admin.post("/api/v1/finances/invoices", json=invoice_payload()).json()
    assert (
        admin.post(
            f"/api/v1/finances/invoices/{invoice['id']}/issue",
            json={"version": invoice["version"]},
        ).status_code
        == 200
    )
    blocked = admin.post(
        f"/api/v1/repairs/1/parts/{allocation_id}/actions",
        json={
            "request_key": str(uuid4()),
            "version": repair["version"],
            "action": "return",
            "reason": "Attempt to revise billed parts",
        },
    )
    assert blocked.status_code == 409
    latest = admin.get("/api/v1/repairs/1").json()
    assert latest["parts"][-1]["state"] == "used"


def test_invoice_export_includes_drafts(admin):
    row = admin.post("/api/v1/finances/invoices", json=invoice_payload()).json()
    export = admin.get("/api/v1/finances/export.csv?kind=invoices")
    assert export.status_code == 200
    records = list(csv.DictReader(io.StringIO(export.text.lstrip("\ufeff"))))
    draft = next(item for item in records if item["number"] == row["number"])
    assert draft["state"] == "draft" and draft["issued_utc"] == ""
    assert draft["balance_cents"] == "8900"


def test_finance_csrf_origin_and_no_public_details(admin):
    body = pay_payload()
    assert (
        admin.post(
            "/api/v1/finances/payments", json=body, headers={"X-CSRF-Token": "wrong"}
        ).status_code
        == 403
    )
    assert (
        admin.post(
            "/api/v1/finances/payments", json=body, headers={"Origin": "https://foreign.example"}
        ).status_code
        == 403
    )
    assert admin.get("/api/v1/finances/payments").json()["total"] > 0


def test_partial_full_refund_correction_idempotency_and_balance(admin, app):
    first = pay_payload(amount=2000)
    response = admin.post("/api/v1/finances/payments", json=first)
    assert response.status_code == 201, response.text
    assert admin.post("/api/v1/finances/payments", json=first).json()["id"] == response.json()["id"]
    assert (
        admin.post("/api/v1/finances/payments", json={**first, "amount_cents": 3000}).status_code
        == 409
    )
    balance = admin.get("/api/v1/finances/repairs/1/balance").json()
    assert balance["paid_cents"] == 2000 and balance["balance_cents"] == 6900
    correction = {
        "request_key": str(uuid4()),
        "amount_cents": 1500,
        "method": "cash",
        "reason": "Wrong card entry",
    }
    path = f"/api/v1/finances/payments/{response.json()['id']}/correct"
    assert admin.post(path, json=correction).status_code == 200
    assert admin.post(path, json=correction).status_code == 200
    assert admin.post(path, json={**correction, "amount_cents": 1600}).status_code == 409
    assert admin.post(path, json={**correction, "request_key": str(uuid4())}).status_code == 409
    entries = admin.get("/api/v1/finances/payments?repair_id=1").json()["items"]
    assert next(item for item in entries if item["id"] == response.json()["id"])["is_corrected"]
    assert admin.get("/api/v1/finances/repairs/1/balance").json()["paid_cents"] == 1500
    refund = pay_payload(amount=500, method="cash")
    assert admin.post("/api/v1/finances/refunds", json=refund).status_code == 201
    assert (
        admin.post(
            "/api/v1/finances/refunds",
            json={**refund, "request_key": str(uuid4()), "amount_cents": 1001},
        ).status_code
        == 409
    )
    assert admin.get("/api/v1/finances/repairs/1/balance").json()["balance_cents"] == 7900
    assert admin.post("/api/v1/finances/payments", json=pay_payload(amount=7901)).status_code == 409
    assert admin.post("/api/v1/finances/payments", json=pay_payload(amount=7900)).status_code == 201
    assert admin.get("/api/v1/finances/repairs/1/balance").json()["balance_cents"] == 0
    with app.state.database.session_factory() as db:
        assert (
            db.scalar(select(func.sum(Payment.amount_cents)).where(Payment.repair_id == 1)) == 8900
        )


def test_invoice_status_payment_and_cancel_guard(admin):
    row = admin.post("/api/v1/finances/invoices", json=invoice_payload()).json()
    issued = admin.post(f"/api/v1/finances/invoices/{row['id']}/issue", json={"version": 1}).json()
    assert issued["status"] == "issued"
    admin.post("/api/v1/finances/payments", json=pay_payload(amount=1000))
    partial = admin.get(f"/api/v1/finances/invoices/{row['id']}").json()
    assert partial["status"] == "partially_paid" and partial["balance_cents"] == 7900
    assert (
        admin.post(f"/api/v1/finances/invoices/{row['id']}/cancel", json={"version": 2}).status_code
        == 409
    )
    admin.post("/api/v1/finances/payments", json=pay_payload(amount=7900))
    assert admin.get(f"/api/v1/finances/invoices/{row['id']}").json()["status"] == "paid"
    admin.post("/api/v1/finances/refunds", json=pay_payload(amount=8900))
    assert (
        admin.post(f"/api/v1/finances/invoices/{row['id']}/cancel", json={"version": 2}).json()[
            "status"
        ]
        == "cancelled"
    )
    replacement = admin.post("/api/v1/finances/invoices", json=invoice_payload())
    assert replacement.status_code == 201
    assert replacement.json()["number"] != row["number"]
    assert admin.get(f"/api/v1/finances/invoices/{row['id']}").json()["status"] == "cancelled"


def test_expense_history_receipt_link_and_csv_guard(admin, app):
    with app.state.database.session_factory() as db:
        receipt = db.scalar(select(StockMovement).where(StockMovement.kind == "receipt"))
        receipt_id, supplier_id = receipt.id, receipt.supplier_id
    body = {
        "category": "parts_purchase",
        "amount_cents": 2000,
        "description": "=SUM(1,1) replacement",
        "occurred_at": int(time.time()),
        "supplier_id": supplier_id,
        "stock_movement_id": receipt_id,
    }
    created = admin.post("/api/v1/finances/expenses", json=body)
    # Fresh demo seed already links the first receipt; choose another recorded delivery.
    if created.status_code == 409:
        with app.state.database.session_factory() as db:
            receipt = db.scalar(
                select(StockMovement).where(
                    StockMovement.kind == "receipt", StockMovement.id != receipt_id
                )
            )
            body.update(stock_movement_id=receipt.id, supplier_id=receipt.supplier_id)
        created = admin.post("/api/v1/finances/expenses", json=body)
    assert created.status_code == 201, created.text
    row = created.json()
    assert admin.post("/api/v1/finances/expenses", json=body).status_code == 409
    changed = admin.patch(
        f"/api/v1/finances/expenses/{row['id']}", json={**body, "amount_cents": 2500, "version": 1}
    )
    assert changed.status_code == 200, changed.text
    detail = admin.get(f"/api/v1/finances/expenses/{row['id']}").json()
    assert len(detail["changes"]) == 2
    assert detail["changes"][0]["before"] == {}
    assert detail["changes"][1]["before"]["amount_cents"] == 2000
    exported = admin.get("/api/v1/finances/export.csv?kind=expenses")
    rows = list(csv.reader(io.StringIO(exported.text.lstrip("\ufeff"))))
    assert any(item[4].startswith("'=SUM") for item in rows[1:])


def test_dashboard_separates_cash_expense_and_repair_cost(admin, app):
    response = admin.get("/api/v1/finances/dashboard")
    assert response.status_code == 200, response.text
    data = response.json()
    with app.state.database.session_factory() as db:
        assert data["received_cents"] == sum(
            p.amount_cents for p in db.scalars(select(Payment)) if p.amount_cents > 0
        )
        assert data["expenses_cents"] == sum(e.amount_cents for e in db.scalars(select(Expense)))
        assert data["net_cash_flow_cents"] == data["net_payments_cents"] - data["expenses_cents"]
        assert data["repair_cost_cents"] >= sum(
            p.quantity * p.purchase_price_cents
            for p in db.scalars(select(RepairPart))
            if p.state == "used" and db.get(Repair, p.repair_id).status == "completed"
        )
    assert data["monthly"] and data["top_services"]


def test_gross_margin_excludes_invoice_tax(admin, app):
    with app.state.database.session_factory() as db:
        invoice = db.scalar(select(Invoice).where(Invoice.state == "issued"))
        original = invoice.total_cents
        invoice.tax_cents = 540
        invoice.total_cents = original + 540
        db.commit()
        repair_id = invoice.repair_id
    rows = admin.get("/api/v1/finances/dashboard").json()["repair_profitability"]
    row = next(item for item in rows if item["repair_id"] == repair_id)
    assert row["revenue_cents"] == original
    assert row["gross_profit_cents"] == original - row["cost_cents"]


def test_labor_cost_and_public_privacy(admin):
    repair = admin.get("/api/v1/repairs/1").json()
    response = admin.patch(
        "/api/v1/finances/repairs/1/labor-cost",
        json={"amount_cents": 2200, "version": repair["version"]},
    )
    assert response.status_code == 200
    assert (
        admin.patch(
            "/api/v1/finances/repairs/1/labor-cost",
            json={"amount_cents": 2500, "version": repair["version"]},
        ).status_code
        == 409
    )
    public = admin.get(
        "/api/v1/public/track", headers={"X-Tracking-Token": repair["tracking_path"].split("#")[1]}
    )
    assert public.status_code == 200
    assert "labor_cost_cents" not in public.text and "payments" not in public.text


def test_finance_permissions(technician):
    paths = [
        "dashboard",
        "payments",
        "expenses",
        "invoices",
        "export.csv?kind=payments",
        "repairs/1/balance",
        "invoices/1/pdf",
    ]
    for path in paths:
        assert technician.get(f"/api/v1/finances/{path}").status_code == 403
    assert technician.post("/api/v1/finances/payments", json=pay_payload()).status_code == 403


def test_concurrent_duplicate_payment_one_posted(app, admin):
    body = pay_payload()

    def send():
        response = admin.post("/api/v1/finances/payments", json=body)
        return response.status_code, response.json()

    with ThreadPoolExecutor(max_workers=2) as executor:
        results = list(executor.map(lambda _: send(), range(2)))
    assert [status for status, _ in results] == [201, 201]
    assert results[0][1]["id"] == results[1][1]["id"]
    with app.state.database.session_factory() as db:
        assert (
            db.scalar(select(func.count()).select_from(Payment).where(Payment.repair_id == 1)) == 1
        )


def test_competing_payments_cannot_overpay(app, admin):
    bodies = [pay_payload(amount=6000), pay_payload(amount=6000)]
    with ThreadPoolExecutor(max_workers=2) as executor:
        results = list(
            executor.map(
                lambda body: admin.post("/api/v1/finances/payments", json=body).status_code,
                bodies,
            )
        )
    assert sorted(results) == [201, 409]
    with app.state.database.session_factory() as db:
        assert (
            db.scalar(select(func.sum(Payment.amount_cents)).where(Payment.repair_id == 1)) == 6000
        )


def test_seed_idempotent_and_clean_database(client, app, seeded):
    with app.state.database.session_factory() as db:
        assert seed_finance(db) is False
        assert db.scalar(select(func.count()).select_from(Invoice)) > 0
