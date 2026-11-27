"""Real SQLite ledger, inventory permissions, repair snapshots and concurrent commands."""

from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select, text
from sqlalchemy.exc import IntegrityError

from backend.models import Part, RepairPart, StockMovement


def part_payload(**changes):
    return {
        "sku": "QA-" + uuid4().hex[:12],
        "name": "Example replacement display",
        "description": "Compatible demo display",
        "category": "smartphone",
        "compatible_models": ["Example 13"],
        "purchase_price_cents": 505,
        "sale_price_cents": 1010,
        "minimum_stock": 2,
        "opening_quantity": 5,
        "request_key": str(uuid4()),
        **changes,
    }


@pytest.fixture
def part(admin):
    response = admin.post("/api/v1/inventory/parts", json=part_payload())
    assert response.status_code == 201, response.text
    return response.json()


@pytest.fixture
def order(admin):
    response = admin.post(
        "/api/v1/repairs",
        json={
            "request_key": str(uuid4()),
            "customer_id": 1,
            "device": "Example phone",
            "category": "smartphone",
            "issue": "The display is damaged and needs replacement.",
            "assigned_to_id": 2,
            "estimate_cents": 3000,
        },
    )
    assert response.status_code == 201, response.text
    return response.json()


def reserve_body(order, part, quantity=1):
    return {
        "request_key": str(uuid4()),
        "version": order["version"],
        "part_id": part["id"],
        "part_version": part["version"],
        "quantity": quantity,
    }


def reserve(admin, order, part, quantity=1):
    response = admin.post(
        f"/api/v1/repairs/{order['id']}/parts", json=reserve_body(order, part, quantity)
    )
    assert response.status_code == 201, response.text
    return response.json()


def action(admin, order, kind, key=None):
    body = {
        "request_key": key or str(uuid4()),
        "version": order["version"],
        "action": kind,
        "reason": "Fictional operation test",
    }
    return admin.post(
        f"/api/v1/repairs/{order['id']}/parts/{order['parts'][-1]['id']}/actions", json=body
    )


def edit_body(part, **changes):
    return {
        key: part[key]
        for key in (
            "sku",
            "name",
            "description",
            "category",
            "compatible_models",
            "purchase_price_cents",
            "sale_price_cents",
            "minimum_stock",
            "supplier_id",
            "is_active",
            "version",
        )
    } | changes


def stock_body(part, **changes):
    return {
        "request_key": str(uuid4()),
        "version": part["version"],
        "kind": "receipt",
        "quantity": 3,
        "reason": "Delivery for testing",
        **changes,
    }


def test_unique_sku_is_normalized_and_archived_history_remains(admin, part):
    path = f"/api/v1/inventory/parts/{part['id']}"
    archived = admin.patch(path, json=edit_body(part, is_active=False)).json()
    duplicate = admin.post("/api/v1/inventory/parts", json=part_payload(sku=part["sku"].lower()))
    assert duplicate.status_code == 409
    assert (
        admin.get("/api/v1/inventory/parts?active=archived&q=" + part["sku"]).json()["total"] == 1
    )
    assert admin.get(f"/api/v1/inventory/movements?part_id={part['id']}").json()["total"] == 1
    assert admin.post(path + "/movements", json=stock_body(archived)).status_code == 409
    restored = admin.patch(path, json=edit_body(archived, is_active=True))
    assert restored.status_code == 200
    assert admin.patch(path, json=edit_body(part, name="Stale update")).status_code == 409


def test_part_create_retry_and_opening_stock_are_atomic(admin):
    body = part_payload(opening_quantity=7)
    first = admin.post("/api/v1/inventory/parts", json=body)
    second = admin.post("/api/v1/inventory/parts", json=body)
    assert first.status_code == second.status_code == 201
    assert first.json()["id"] == second.json()["id"]
    assert second.json()["on_hand"] == 7
    movements = admin.get(f"/api/v1/inventory/movements?part_id={first.json()['id']}").json()
    assert movements["total"] == 1 and movements["items"][0]["actor"]
    assert (
        admin.post("/api/v1/inventory/parts", json={**body, "opening_quantity": 8}).status_code
        == 409
    )


@pytest.mark.parametrize(
    "field,value",
    [
        ("sale_price_cents", 1.5),
        ("opening_quantity", -1),
        ("sku", "Bad SKU!"),
        ("minimum_stock", -1),
        ("compatible_models", ["x" * 101]),
    ],
)
def test_part_input_rejects_invalid_data(admin, field, value):
    assert (
        admin.post("/api/v1/inventory/parts", json=part_payload(**{field: value})).status_code
        == 422
    )


def test_stock_operations_and_receipt_prices_are_historically_preserved(admin, part):
    supplier = admin.post(
        "/api/v1/inventory/suppliers", json={"name": "QA Supplier", "email": "qa@example.com"}
    ).json()
    path = f"/api/v1/inventory/parts/{part['id']}/movements"
    body = stock_body(part, supplier_id=supplier["id"], purchase_price_cents=499)
    updated = admin.post(path, json=body).json()
    assert updated["on_hand"] == 8
    assert admin.post(path, json=body).json()["on_hand"] == 8
    assert admin.post(path, json={**body, "quantity": 4}).status_code == 409
    for kind, quantity, expected in [("write_off", 2, 6), ("return", 1, 7), ("adjustment", -2, 5)]:
        response = admin.post(path, json=stock_body(updated, kind=kind, quantity=quantity))
        assert response.status_code == 200, response.text
        updated = response.json()
        assert updated["on_hand"] == expected
    receipts = admin.get(
        f"/api/v1/inventory/movements?supplier_id={supplier['id']}&kind=receipt"
    ).json()
    assert receipts["total"] == 1 and receipts["items"][0]["purchase_price_cents"] == 499
    assert admin.get(f"/api/v1/inventory/suppliers/{supplier['id']}").json()["receipt_count"] == 1


def test_reserve_use_release_and_return_keep_balances_and_history(admin, order, part, app):
    row = reserve(admin, order, part, 2)
    path = f"/api/v1/inventory/parts/{part['id']}"
    inventory = admin.get(path).json()
    assert (inventory["on_hand"], inventory["reserved"], inventory["available"]) == (5, 2, 3)
    assert row["parts_total_cents"] == 2020 and row["total_cents"] == 5020
    used = action(admin, row, "use")
    assert used.status_code == 200
    row = used.json()
    assert admin.get(path).json()["on_hand"] == 3
    assert admin.get(path).json()["reserved"] == 0
    assert action(admin, row, "use").status_code == 409
    returned = action(admin, row, "return")
    assert returned.status_code == 200
    row = returned.json()
    assert row["parts"][-1]["state"] == "returned" and row["parts_total_cents"] == 0
    assert admin.get(path).json()["on_hand"] == 5
    assert action(admin, row, "return").status_code == 409
    next_row = reserve(admin, row, admin.get(path).json(), 1)
    assert action(admin, next_row, "release").json()["parts"][-1]["state"] == "released"
    with app.state.database.session_factory() as db:
        on_hand, reserved = db.execute(
            select(
                func.sum(StockMovement.delta_on_hand), func.sum(StockMovement.delta_reserved)
            ).where(StockMovement.part_id == part["id"])
        ).one()
        actual = db.get(Part, part["id"])
        assert (actual.on_hand, actual.reserved) == (on_hand, reserved) == (5, 0)


def test_reserved_stock_cannot_be_written_off_or_overreserved(admin, part, order, app):
    row = reserve(admin, order, part, 4)
    fresh = admin.get(f"/api/v1/inventory/parts/{part['id']}").json()
    assert (
        admin.post(
            f"/api/v1/inventory/parts/{part['id']}/movements",
            json=stock_body(fresh, kind="write_off", quantity=2),
        ).status_code
        == 409
    )
    assert (
        admin.post(
            f"/api/v1/repairs/{row['id']}/parts", json=reserve_body(row, fresh, 2)
        ).status_code
        == 409
    )
    assert admin.get(f"/api/v1/inventory/parts/{part['id']}").json()["reserved"] == 4
    with app.state.database.session_factory() as db:
        assert (
            db.scalar(
                select(func.count())
                .select_from(RepairPart)
                .where(RepairPart.repair_id == row["id"])
            )
            == 1
        )


def test_cancellation_releases_reserves_and_finalized_repairs_lock_parts(admin, part, order):
    row = reserve(admin, order, part, 3)
    cancelled = admin.patch(
        f"/api/v1/repairs/{row['id']}/status",
        json={"status": "cancelled", "version": row["version"]},
    )
    assert cancelled.status_code == 200
    row = cancelled.json()
    assert row["parts"][0]["state"] == "released" and row["parts_total_cents"] == 0
    fresh = admin.get(f"/api/v1/inventory/parts/{part['id']}").json()
    assert fresh["reserved"] == 0 and fresh["on_hand"] == 5
    assert (
        admin.post(f"/api/v1/repairs/{row['id']}/parts", json=reserve_body(row, fresh)).status_code
        == 409
    )


def test_prices_are_snapshots_and_public_tracking_omits_purchase_and_supplier_data(
    admin, part, order
):
    row = reserve(admin, order, part, 2)
    fresh = admin.get(f"/api/v1/inventory/parts/{part['id']}").json()
    admin.patch(
        f"/api/v1/inventory/parts/{part['id']}",
        json=edit_body(
            fresh, sale_price_cents=9999, purchase_price_cents=7777, name="New catalog name"
        ),
    )
    row = action(admin, row, "use").json()
    assert row["parts"][0]["sale_price_cents"] == 1010 and row["parts_total_cents"] == 2020
    assert row["parts"][0]["name"] == part["name"]
    token = row["tracking_path"].split("#")[1]
    tracked = admin.get("/api/v1/public/track", headers={"X-Tracking-Token": token})
    assert tracked.json()["total_cents"] == row["total_cents"]
    assert all(
        key not in tracked.text
        for key in ["purchase_price", "supplier", "reserved", "actor", "internal_notes"]
    )
    movements = admin.get(f"/api/v1/inventory/movements?part_id={part['id']}&kind=use").json()
    assert movements["items"][0]["purchase_price_cents"] == 505


def test_completion_requires_resolutions_and_completed_total_includes_parts(admin, part, order):
    row = reserve(admin, order, part)
    for status in ["diagnosing", "in_progress", "testing", "ready"]:
        row = admin.patch(
            f"/api/v1/repairs/{row['id']}/status",
            json={"status": status, "version": row["version"]},
        ).json()
    before = admin.get("/api/v1/dashboard").json()["completed_total_cents"]
    assert (
        admin.patch(
            f"/api/v1/repairs/{row['id']}/status",
            json={"status": "completed", "version": row["version"]},
        ).status_code
        == 409
    )
    row = action(admin, row, "use").json()
    row = admin.patch(
        f"/api/v1/repairs/{row['id']}/status",
        json={"status": "completed", "version": row["version"]},
    ).json()
    assert admin.get("/api/v1/dashboard").json()["completed_total_cents"] == before + 4010
    assert action(admin, row, "return").status_code == 409


def test_inventory_metrics_are_calculated_from_physical_balances(admin, app):
    data = admin.get("/api/v1/inventory/dashboard").json()
    with app.state.database.session_factory() as db:
        parts = db.scalars(select(Part)).all()
        assert data["total_units"] == sum(p.on_hand for p in parts)
        assert data["stock_value_cents"] == sum(p.on_hand * p.purchase_price_cents for p in parts)
        assert data["low_stock"] == sum(
            p.is_active and 0 < p.on_hand - p.reserved <= p.minimum_stock for p in parts
        )
        assert data["out_of_stock"] == sum(p.is_active and p.on_hand == p.reserved for p in parts)


@pytest.mark.parametrize(
    "path",
    [
        "/inventory/dashboard",
        "/inventory/parts",
        "/inventory/parts/1",
        "/inventory/movements",
        "/inventory/suppliers",
        "/inventory/suppliers/1",
    ],
)
def test_global_inventory_requires_admin_and_anonymous_is_denied(technician, path):
    assert technician.get("/api/v1" + path).status_code == 403
    cookies = technician.cookies
    technician.cookies.clear()
    assert technician.get("/api/v1" + path).status_code == 401
    technician.cookies = cookies


def test_technician_can_only_reserve_and_use_for_assigned_repairs(admin, part, order, app, sign_in):
    tech = TestClient(app)
    try:
        sign_in(tech, email="jamie@example.com")
        available = tech.get(f"/api/v1/repairs/{order['id']}/available-parts").json()
        assert available["total"] > 0
        assert "purchase_price_cents" not in str(available) and "supplier" not in str(available)
        row = reserve(tech, order, part)
        assert action(tech, row, "use").status_code == 200
        other = next(
            r
            for r in admin.get("/api/v1/repairs?page_size=50").json()["items"]
            if r["assignee"] and r["assignee"]["id"] == 3
        )
        assert tech.get(f"/api/v1/repairs/{other['id']}/available-parts").status_code == 404
        assert (
            tech.post(
                f"/api/v1/repairs/{other['id']}/parts", json=reserve_body(other, part)
            ).status_code
            == 404
        )
        assert (
            tech.post(
                f"/api/v1/repairs/{other['id']}/parts/{row['parts'][0]['id']}/actions",
                json={
                    "request_key": str(uuid4()),
                    "version": 1,
                    "action": "use",
                    "reason": "Unauthorized use",
                },
            ).status_code
            == 404
        )
        assert tech.post("/api/v1/inventory/parts", json=part_payload()).status_code == 403
        assert (
            tech.post(
                f"/api/v1/inventory/parts/{part['id']}/movements", json=stock_body(part)
            ).status_code
            == 403
        )
    finally:
        tech.close()


def test_stock_commands_enforce_csrf_and_same_origin(admin, part):
    path = f"/api/v1/inventory/parts/{part['id']}/movements"
    assert admin.post(path, json=stock_body(part), headers={"X-CSRF-Token": ""}).status_code == 403
    assert (
        admin.post(
            path, json=stock_body(part), headers={"Origin": "https://evil.example"}
        ).status_code
        == 403
    )
    assert admin.post(path, json=stock_body(part, reason="")).status_code == 422
    assert admin.post(path, json=stock_body(part, quantity=0)).status_code == 422


def concurrent(app, admin, path, bodies):
    # Do not enter nested lifespan contexts: preserve the already-running fixture application.
    def send(body):
        browser = TestClient(app, cookies=dict(admin.cookies), headers=dict(admin.headers))
        try:
            return browser.post(path, json=body)
        finally:
            browser.close()

    with ThreadPoolExecutor(max_workers=2) as pool:
        return list(pool.map(send, bodies))


def test_concurrent_repeated_consumption_decrements_only_once(admin, part, order, app):
    row = reserve(admin, order, part, 2)
    path = f"/api/v1/repairs/{row['id']}/parts/{row['parts'][0]['id']}/actions"
    body = {
        "request_key": str(uuid4()),
        "version": row["version"],
        "action": "use",
        "reason": "Concurrent installation",
    }
    results = concurrent(app, admin, path, [body, body])
    assert [r.status_code for r in results] == [200, 200]
    fresh = admin.get(f"/api/v1/inventory/parts/{part['id']}").json()
    assert (fresh["on_hand"], fresh["reserved"]) == (3, 0)
    assert (
        admin.get(f"/api/v1/inventory/movements?part_id={part['id']}&kind=use").json()["total"] == 1
    )


def test_competing_reservations_cannot_overbook(admin, part, order, app):
    path = f"/api/v1/repairs/{order['id']}/parts"
    bodies = [reserve_body(order, part, 4), reserve_body(order, part, 4)]
    results = concurrent(app, admin, path, bodies)
    assert sorted(r.status_code for r in results) == [201, 409]
    assert admin.get(f"/api/v1/inventory/parts/{part['id']}").json()["reserved"] == 4


def test_different_repairs_compete_for_one_physical_balance(admin, part, order, app):
    other = admin.post(
        "/api/v1/repairs",
        json={
            "request_key": str(uuid4()),
            "customer_id": 1,
            "device": "Another example phone",
            "category": "smartphone",
            "issue": "Another damaged display for testing.",
        },
    ).json()

    def worker(repair):
        browser = TestClient(app, cookies=dict(admin.cookies), headers=dict(admin.headers))
        try:
            return browser.post(
                f"/api/v1/repairs/{repair['id']}/parts", json=reserve_body(repair, part, 4)
            )
        finally:
            browser.close()

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(worker, [order, other]))
    assert sorted(result.status_code for result in results) == [201, 409]
    with app.state.database.session_factory() as db:
        assert db.get(Part, part["id"]).reserved == 4
        assert (
            db.scalar(
                select(func.count()).select_from(RepairPart).where(RepairPart.part_id == part["id"])
            )
            == 1
        )


@pytest.mark.parametrize(
    "method,path,body",
    [
        ("POST", "/inventory/suppliers", {"name": "Unauthorized supplier"}),
        ("PATCH", "/inventory/suppliers/1", {"name": "Unauthorized supplier", "version": 1}),
        ("PATCH", "/inventory/parts/1", {**part_payload(), "version": 1}),
    ],
)
def test_catalog_writes_require_administrator(technician, method, path, body):
    body = {
        key: value for key, value in body.items() if key not in {"request_key", "opening_quantity"}
    }
    assert technician.request(method, "/api/v1" + path, json=body).status_code == 403


def test_foreign_allocation_id_cannot_be_used_on_an_accessible_repair(admin, part, order):
    row = reserve(admin, order, part)
    other = admin.get("/api/v1/repairs?q=SH-DEMO0002").json()["items"][0]
    response = admin.post(
        f"/api/v1/repairs/{other['id']}/parts/{row['parts'][0]['id']}/actions",
        json={
            "request_key": str(uuid4()),
            "version": other["version"],
            "action": "use",
            "reason": "Forged allocation",
        },
    )
    assert response.status_code == 404


def test_database_constraints_and_failed_writes_roll_back(admin, part, app):
    with app.state.database.session_factory() as db:
        with pytest.raises(IntegrityError):
            db.execute(text("UPDATE parts SET on_hand=-1 WHERE id=:id"), {"id": part["id"]})
            db.commit()
        db.rollback()
        assert db.get(Part, part["id"]).on_hand == 5


def test_supplier_edit_archive_and_delivery_filter_preserve_relationships(admin, part):
    body = {
        "name": "Fictional Supplier",
        "contact_name": "Example Contact",
        "email": "supply@example.com",
    }
    supplier = admin.post("/api/v1/inventory/suppliers", json=body).json()
    linked = admin.patch(
        f"/api/v1/inventory/parts/{part['id']}", json=edit_body(part, supplier_id=supplier["id"])
    ).json()
    moved = admin.post(
        f"/api/v1/inventory/parts/{part['id']}/movements", json=stock_body(linked)
    ).json()
    archived = admin.patch(
        f"/api/v1/inventory/suppliers/{supplier['id']}",
        json={**body, "version": supplier["version"], "is_active": False},
    )
    assert archived.status_code == 200
    assert (
        admin.patch(
            f"/api/v1/inventory/suppliers/{supplier['id']}", json={**body, "version": 1}
        ).status_code
        == 409
    )
    assert admin.get("/api/v1/inventory/suppliers?q=Fictional&active=archived").json()["total"] == 1
    assert admin.get(f"/api/v1/inventory/suppliers/{supplier['id']}").json()["part_count"] == 1
    receipts = admin.get(
        f"/api/v1/inventory/movements?supplier_id={supplier['id']}&incoming=true"
    ).json()
    assert receipts["total"] == 1 and receipts["items"][0]["kind"] == "receipt"
    # Explicitly choosing no supplier overrides an archived preferred supplier.
    assert (
        admin.post(
            f"/api/v1/inventory/parts/{part['id']}/movements",
            json=stock_body(moved, supplier_id=None),
        ).status_code
        == 200
    )


def test_cancel_and_release_are_rolled_back_together_on_audit_failure(
    admin, part, order, app, monkeypatch
):
    from backend.services import repairs

    row = reserve(admin, order, part, 2)
    original = repairs.audit

    def failing_audit(db, user, event, *args):
        if event == "repair.status_changed":
            raise RuntimeError("Injected commit failure")
        return original(db, user, event, *args)

    monkeypatch.setattr(repairs, "audit", failing_audit)
    with pytest.raises(RuntimeError):
        admin.patch(
            f"/api/v1/repairs/{row['id']}/status",
            json={"status": "cancelled", "version": row["version"]},
        )
    fresh = admin.get(f"/api/v1/repairs/{row['id']}").json()
    assert fresh["status"] == "received" and fresh["parts"][0]["state"] == "reserved"
    assert admin.get(f"/api/v1/inventory/parts/{part['id']}").json()["reserved"] == 2
    assert (
        admin.get(f"/api/v1/inventory/movements?part_id={part['id']}&kind=release").json()["total"]
        == 0
    )


def test_parts_lock_currency_before_the_first_service_or_repair(client, app):
    from backend.core.security import hash_password
    from backend.models import User

    with app.state.database.session_factory() as db:
        db.add(
            User(
                name="QA Admin",
                email="qa@example.com",
                role="admin",
                password_hash=hash_password("Currency test password!"),
            )
        )
        db.commit()
    auth = client.post(
        "/api/v1/auth/login",
        json={"email": "qa@example.com", "password": "Currency test password!"},
    ).json()
    client.headers["X-CSRF-Token"] = auth["csrf_token"]
    assert (
        client.post("/api/v1/inventory/parts", json=part_payload(opening_quantity=0)).status_code
        == 201
    )
    settings = client.get("/api/v1/settings").json()
    assert client.put("/api/v1/settings", json={**settings, "currency": "USD"}).status_code == 409


def test_inventory_seed_is_opt_in_non_destructive_and_ledger_reconciles(client, app, seeded):
    from scripts.seed_inventory import seed

    with app.state.database.session_factory() as db:
        before = [(p.id, p.on_hand, p.reserved) for p in db.scalars(select(Part).order_by(Part.id))]
        assert not seed(db)
        assert [
            (p.id, p.on_hand, p.reserved) for p in db.scalars(select(Part).order_by(Part.id))
        ] == before
        for part in db.scalars(select(Part)):
            balance = db.execute(
                select(
                    func.sum(StockMovement.delta_on_hand), func.sum(StockMovement.delta_reserved)
                ).where(StockMovement.part_id == part.id)
            ).one()
            assert balance == (part.on_hand, part.reserved)


def test_supplied_parts_remain_listed_when_preferred_supplier_changes(admin, part):
    supplier = admin.post(
        "/api/v1/inventory/suppliers", json={"name": "Historical Supplier"}
    ).json()
    response = admin.post(
        f"/api/v1/inventory/parts/{part['id']}/movements",
        json=stock_body(part, supplier_id=supplier["id"]),
    )
    assert response.status_code == 200
    assert response.json()["supplier_id"] is None
    detail = admin.get(f"/api/v1/inventory/suppliers/{supplier['id']}").json()
    assert detail["part_count"] == 1
    assert (
        admin.get(f"/api/v1/inventory/parts?supplier_id={supplier['id']}").json()["items"][0]["id"]
        == part["id"]
    )


def test_seed_refuses_clean_business_database(client, app):
    from scripts.seed_inventory import seed

    with app.state.database.session_factory() as db:
        with pytest.raises(ValueError, match="demo database"):
            seed(db)
        assert db.scalar(select(func.count()).select_from(Part)) == 0


@pytest.mark.parametrize(
    "sort", ["name", "sku", "newest", "available_asc", "available_desc", "price_asc", "price_desc"]
)
def test_filters_sort_and_pagination_use_real_rows(admin, sort):
    result = admin.get("/api/v1/inventory/parts?sort=" + sort + "&page_size=50").json()
    assert result["total"] >= 14
    rows = result["items"]
    if sort.startswith("price"):
        assert [r["sale_price_cents"] for r in rows] == sorted(
            [r["sale_price_cents"] for r in rows], reverse=sort.endswith("desc")
        )
    if sort.startswith("available"):
        assert [r["available"] for r in rows] == sorted(
            [r["available"] for r in rows], reverse=sort.endswith("desc")
        )
    assert admin.get("/api/v1/inventory/parts?q=%25").json()["total"] == 0
    for row in admin.get("/api/v1/inventory/parts?availability=out").json()["items"]:
        assert row["available"] == 0
    first = admin.get("/api/v1/inventory/parts?page_size=2").json()["items"]
    second = admin.get("/api/v1/inventory/parts?page_size=2&page=2").json()["items"]
    assert {r["id"] for r in first}.isdisjoint(r["id"] for r in second)
