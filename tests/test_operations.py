"""New order/customer workflows, scoped activity and public/private boundaries."""

from datetime import UTC, datetime
from uuid import uuid4

import pytest
from sqlalchemy import func, select

from backend.models import Repair


def staff_payload(admin, **overrides):
    customer_id = admin.get("/api/v1/customers").json()["items"][0]["id"]
    return {
        "request_key": str(uuid4()),
        "customer_id": customer_id,
        "device": "Portfolio test laptop",
        "category": "laptop",
        "issue": "The display flickers while the laptop is in use.",
        **overrides,
    }


def test_customer_create_search_edit_version_and_repair_history(admin):
    data = {
        "name": "Fictional Customer",
        "email": "fiction@example.com",
        "phone": "+1 202-555-0100",
    }
    created = admin.post("/api/v1/customers", json=data)
    assert created.status_code == 201
    row = created.json()
    result = admin.get("/api/v1/customers?q=fiction%40example.com").json()
    assert result["total"] == 1 and result["items"][0]["id"] == row["id"]
    update = admin.patch(
        f"/api/v1/customers/{row['id']}",
        json={**data, "name": "Updated Customer", "version": row["version"]},
    )
    assert update.status_code == 200
    assert update.json()["version"] == 2
    assert (
        admin.patch(f"/api/v1/customers/{row['id']}", json={**data, "version": 1}).status_code
        == 409
    )
    order = admin.post("/api/v1/repairs", json=staff_payload(admin, customer_id=row["id"])).json()
    history = admin.get(f"/api/v1/customers/{row['id']}/repairs").json()
    assert [entry["id"] for entry in history["items"]] == [order["id"]]
    assert admin.get(f"/api/v1/customers/{row['id']}").json()["active_repairs"] == 1


def test_customer_edit_and_order_history_are_one_transaction(admin, app):
    order = admin.get("/api/v1/repairs").json()["items"][0]
    customer = admin.get(f"/api/v1/customers/{order['customer']['id']}").json()
    response = admin.patch(
        f"/api/v1/customers/{customer['id']}",
        json={
            "name": "Corrected name",
            "email": customer["email"],
            "phone": customer["phone"],
            "version": customer["version"],
        },
    )
    assert response.status_code == 200
    detail = admin.get(f"/api/v1/repairs/{order['id']}").json()
    assert detail["customer"]["name"] == "Corrected name"
    assert detail["version"] > order["version"]
    assert any(item["kind"] == "customer.updated" for item in detail["changes"])


def test_staff_creation_with_new_customer_estimate_and_idempotent_retry(admin, app):
    body = staff_payload(admin)
    body.pop("customer_id")
    body.update(
        customer={"name": "New Customer", "email": "new.customer@example.com", "phone": ""},
        estimate_cents=12345,
    )
    before = admin.get("/api/v1/customers").json()["total"]
    first = admin.post("/api/v1/repairs", json=body)
    second = admin.post("/api/v1/repairs", json=body)
    assert first.status_code == second.status_code == 201
    assert first.json()["id"] == second.json()["id"]
    assert first.json()["total_cents"] == 12345
    assert admin.get("/api/v1/customers").json()["total"] == before + 1
    assert first.json()["history"][0]["actor"] == "Alex Morgan"


def test_invalid_assignment_rolls_back_nested_customer(admin):
    before = admin.get("/api/v1/customers").json()["total"]
    body = staff_payload(admin, assigned_to_id=99999)
    body.pop("customer_id")
    body["customer"] = {"name": "No orphan", "email": "orphan@example.com"}
    assert admin.post("/api/v1/repairs", json=body).status_code == 422
    assert admin.get("/api/v1/customers").json()["total"] == before


def test_order_details_edit_and_history(admin):
    order = admin.post("/api/v1/repairs", json=staff_payload(admin)).json()
    body = {
        "customer_id": order["customer"]["id"],
        "category": "laptop",
        "device": "Updated laptop model",
        "issue": "A corrected description of the display problem.",
        "service_id": None,
        "version": order["version"],
    }
    response = admin.patch(f"/api/v1/repairs/{order['id']}/details", json=body)
    assert response.status_code == 200
    updated = response.json()
    assert updated["device"] == body["device"]
    assert any(
        event["details"].get("device", {}).get("after") == body["device"]
        for event in updated["changes"]
    )
    assert admin.patch(f"/api/v1/repairs/{order['id']}/details", json=body).status_code == 409


def test_estimate_edit_logs_exact_price_and_rejects_stale_version(admin):
    order = admin.post("/api/v1/repairs", json=staff_payload(admin, estimate_cents=1001)).json()
    item = order["items"][0]
    body = {
        "description": "Revised estimate",
        "quantity": 2,
        "unit_price_cents": 1575,
        "version": order["version"],
    }
    response = admin.patch(f"/api/v1/repairs/{order['id']}/items/{item['id']}", json=body)
    assert response.status_code == 200 and response.json()["total_cents"] == 3150
    assert any(row["kind"] == "repair.item_updated" for row in response.json()["changes"])
    assert (
        admin.patch(f"/api/v1/repairs/{order['id']}/items/{item['id']}", json=body).status_code
        == 409
    )


def test_comments_visibility_and_replacement_link_do_not_leak_private_data(admin, request_data):
    receipt = admin.post("/api/v1/public/requests", json=request_data).json()
    order = admin.get("/api/v1/repairs?q=" + receipt["reference"]).json()["items"][0]
    path = f"/api/v1/repairs/{order['id']}"
    for visibility, text in [
        ("internal", "Internal-only diagnostic finding"),
        ("public", "We have ordered the replacement display."),
    ]:
        response = admin.post(
            path + "/comments",
            json={"visibility": visibility, "body": text, "version": order["version"]},
        )
        assert response.status_code == 201
        order = response.json()
    token = receipt["tracking_path"].split("#")[1]
    tracking = admin.get("/api/v1/public/track", headers={"X-Tracking-Token": token})
    assert len(tracking.json()["comments"]) == 1
    assert "Internal-only" not in tracking.text
    assert "jordan" not in tracking.text
    assert "author_id" not in tracking.text and "customer" not in tracking.json()
    replacement = admin.post(path + "/tracking-link", json={"version": order["version"]})
    assert replacement.status_code == 200
    assert replacement.json()["tracking_path"] != receipt["tracking_path"]
    assert admin.get("/api/v1/public/track", headers={"X-Tracking-Token": token}).status_code == 404
    new_token = replacement.json()["tracking_path"].split("#")[1]
    assert (
        admin.get("/api/v1/public/track", headers={"X-Tracking-Token": new_token}).status_code
        == 200
    )
    assert admin.post("/api/v1/public/requests", json=request_data).status_code == 409
    assert token not in str(replacement.json()["changes"])


def test_customer_transfer_revokes_prior_tracking_link(admin):
    order = admin.post("/api/v1/repairs", json=staff_payload(admin)).json()
    customer = admin.post(
        "/api/v1/customers", json={"name": "Another customer", "email": "another@example.com"}
    ).json()
    body = {
        "customer_id": customer["id"],
        "category": order["category"],
        "device": order["device"],
        "issue": order["issue"],
        "service_id": None,
        "version": order["version"],
    }
    response = admin.patch(f"/api/v1/repairs/{order['id']}/details", json=body)
    assert response.status_code == 200
    old = order["tracking_path"].split("#")[1]
    assert admin.get("/api/v1/public/track", headers={"X-Tracking-Token": old}).status_code == 404


@pytest.mark.parametrize("path", ["/customers", "/customers/1", "/customers/1/repairs"])
def test_technician_cannot_browse_customers(technician, path):
    assert technician.get("/api/v1" + path).status_code == 403


def test_technician_cannot_create_orders_or_comment_on_another_order(technician, app):
    assert (
        technician.post(
            "/api/v1/repairs",
            json={
                "request_key": str(uuid4()),
                "customer_id": 1,
                "category": "laptop",
                "device": "Test laptop",
                "issue": "The laptop does not power on.",
            },
        ).status_code
        == 403
    )
    with app.state.database.session_factory() as db:
        other = db.scalar(select(Repair).where(Repair.assigned_to_id == 3))
        other_id = other.id
    assert (
        technician.post(
            f"/api/v1/repairs/{other_id}/comments",
            json={"body": "Unauthorized comment", "visibility": "public", "version": 1},
        ).status_code
        == 404
    )
    assert (
        technician.post(
            f"/api/v1/repairs/{other_id}/tracking-link", json={"version": 1}
        ).status_code
        == 404
    )


def test_dashboard_activity_matches_rows_and_is_zero_filled(admin, app):
    data = admin.get("/api/v1/dashboard?days=14").json()
    assert len(data["activity"]) == 14
    assert data["timezone"] == "UTC"
    assert data["new_repairs"] == data["statuses"].get("received", 0)
    assert data["completed_repairs"] == data["statuses"]["completed"]
    before = data["activity"][-1]["created"]
    admin.post("/api/v1/repairs", json=staff_payload(admin))
    after = admin.get("/api/v1/dashboard?days=14").json()
    assert after["activity"][-1]["created"] == before + 1
    assert after["activity"][-1]["date"] == datetime.now(UTC).date().isoformat()
    assert admin.get("/api/v1/dashboard?days=99999").status_code == 422


def test_technician_activity_is_scoped_to_assigned_repairs(technician, app):
    data = technician.get("/api/v1/dashboard?days=30").json()
    with app.state.database.session_factory() as db:
        count = db.scalar(
            select(func.count()).select_from(Repair).where(Repair.assigned_to_id == 2)
        )
    assert sum(point["created"] for point in data["activity"]) == count


@pytest.mark.parametrize(
    "sort", ["newest", "oldest", "updated", "reference", "customer", "cost_asc", "cost_desc"]
)
def test_sorting_uses_stable_server_side_order(admin, sort):
    result = admin.get("/api/v1/repairs?sort=" + sort + "&page_size=50")
    assert result.status_code == 200
    rows = result.json()["items"]
    if sort.startswith("cost"):
        amounts = [row["total_cents"] for row in rows]
        assert amounts == sorted(amounts, reverse=sort.endswith("desc"))
    if sort == "customer":
        names = [row["customer"]["name"].lower() for row in rows]
        assert names == sorted(names)
    assert admin.get("/api/v1/repairs?sort=DROP%20TABLE%20repairs").status_code == 422


def test_category_unassigned_and_customer_literal_search(admin):
    result = admin.get("/api/v1/repairs?category=smartphone&unassigned=true").json()
    assert all(
        row["category"] == "smartphone" and row["assignee"] is None for row in result["items"]
    )
    assert admin.get("/api/v1/repairs?unassigned=true&assignee=2").status_code == 422
    assert admin.get("/api/v1/customers?q=%25").json()["total"] == 0


@pytest.mark.parametrize(
    "method,path,body",
    [
        ("GET", "/customers", None),
        ("GET", "/customers/1", None),
        ("GET", "/customers/1/repairs", None),
        ("POST", "/customers", {"name": "Unauthorized", "email": "test@example.com"}),
        (
            "PATCH",
            "/customers/1",
            {"name": "Unauthorized", "email": "test@example.com", "version": 1},
        ),
        (
            "POST",
            "/repairs/1/comments",
            {"body": "Test comment", "visibility": "public", "version": 1},
        ),
        ("POST", "/repairs/1/tracking-link", {"version": 1}),
        (
            "PATCH",
            "/repairs/1/items/1",
            {"description": "Test item", "quantity": 1, "unit_price_cents": 1, "version": 1},
        ),
    ],
)
def test_new_endpoints_require_authentication(client, method, path, body):
    assert client.request(method, "/api/v1" + path, json=body).status_code == 401


def test_assigned_technician_can_publish_a_customer_update(technician):
    row = technician.get("/api/v1/repairs").json()["items"][0]
    result = technician.post(
        f"/api/v1/repairs/{row['id']}/comments",
        json={
            "body": "The device is being checked.",
            "visibility": "public",
            "version": row["version"],
        },
    )
    assert result.status_code == 201
    token = result.json()["tracking_path"].split("#")[1]
    tracking = technician.get("/api/v1/public/track", headers={"X-Tracking-Token": token}).json()
    assert tracking["comments"][-1]["body"] == "The device is being checked."
