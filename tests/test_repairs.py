"""Assigned-only access, status transitions, integer prices and live aggregates."""

from fastapi.testclient import TestClient
from sqlalchemy import select

from backend.models import Repair, RepairItem


def test_technician_only_sees_assigned_orders(technician, app):
    me = technician.get("/api/v1/auth/me").json()["user"]
    rows = technician.get("/api/v1/repairs?page_size=50").json()
    assert rows["total"] > 0
    assert all(row["assignee"]["id"] == me["id"] for row in rows["items"])
    with app.state.database.session_factory() as db:
        other = db.scalar(select(Repair).where(Repair.assigned_to_id != me["id"]))
        other_id = other.id
    assert technician.get(f"/api/v1/repairs/{other_id}").status_code == 404
    assert (
        technician.patch(
            f"/api/v1/repairs/{other_id}/status", json={"status": "diagnosing", "version": 1}
        ).status_code
        == 404
    )


def test_status_transition_history_tracking_and_version_conflict(admin, app, request_data):
    received = admin.post("/api/v1/public/requests", json=request_data).json()
    record = admin.get("/api/v1/repairs?q=" + received["reference"]).json()["items"][0]
    path = f"/api/v1/repairs/{record['id']}/status"
    assert (
        admin.patch(path, json={"status": "completed", "version": record["version"]}).status_code
        == 409
    )
    response = admin.patch(path, json={"status": "diagnosing", "version": record["version"]})
    assert response.status_code == 200
    result = response.json()
    assert result["version"] == 2 and len(result["history"]) == 2
    assert admin.patch(path, json={"status": "in_progress", "version": 1}).status_code == 409
    token = received["tracking_path"].split("#")[1]
    assert (
        admin.get("/api/v1/public/track", headers={"X-Tracking-Token": token}).json()["status"]
        == "diagnosing"
    )


def test_assignment_enables_technician_access_and_internal_notes_are_private(
    admin, app, sign_in, request_data
):
    reference = admin.post("/api/v1/public/requests", json=request_data).json()["reference"]
    record = admin.get("/api/v1/repairs?q=" + reference).json()["items"][0]
    person = next(
        row for row in admin.get("/api/v1/team").json() if row["email"] == "jamie@example.com"
    )
    result = admin.patch(
        f"/api/v1/repairs/{record['id']}",
        json={
            "assigned_to_id": person["id"],
            "internal_notes": "Private diagnostic note",
            "version": 1,
        },
    )
    assert result.status_code == 200
    tech = TestClient(app)
    try:
        sign_in(tech, email="jamie@example.com")
        detail = tech.get(f"/api/v1/repairs/{record['id']}").json()
        assert detail["internal_notes"] == "Private diagnostic note"
        assert (
            tech.patch(
                f"/api/v1/repairs/{record['id']}",
                json={
                    "assigned_to_id": None,
                    "internal_notes": "test",
                    "version": detail["version"],
                },
            ).status_code
            == 403
        )
    finally:
        tech.close()


def test_estimate_items_use_exact_integer_cents_and_finalized_orders_are_locked(admin):
    rows = admin.get("/api/v1/repairs?page_size=50").json()["items"]
    active = next(row for row in rows if row["status"] == "received")
    path = f"/api/v1/repairs/{active['id']}"
    result = admin.post(
        path + "/items",
        json={
            "description": "Small component",
            "quantity": 3,
            "unit_price_cents": 101,
            "version": active["version"],
        },
    )
    assert result.status_code == 201
    updated = result.json()
    assert updated["total_cents"] == active["total_cents"] + 303
    item = updated["items"][-1]
    result = admin.request(
        "DELETE", path + f"/items/{item['id']}?version={updated['version']}", json={}
    )
    assert result.json()["total_cents"] == active["total_cents"]
    final = next(row for row in rows if row["status"] == "completed")
    assert (
        admin.post(
            f"/api/v1/repairs/{final['id']}/items",
            json={
                "description": "Extra part",
                "quantity": 1,
                "unit_price_cents": 100,
                "version": final["version"],
            },
        ).status_code
        == 409
    )


def test_statistics_change_when_database_changes(admin, app):
    before = admin.get("/api/v1/dashboard").json()
    with app.state.database.session_factory() as db:
        repair = db.scalar(select(Repair).where(Repair.status == "completed"))
        db.add(
            RepairItem(
                repair=repair, description="Aggregate test", quantity=2, unit_price_cents=127
            )
        )
        db.commit()
    after = admin.get("/api/v1/dashboard").json()
    assert after["completed_total_cents"] == before["completed_total_cents"] + 254
    assert after["total_repairs"] == 16


def test_filters_and_pagination_are_real(admin):
    assert admin.get("/api/v1/repairs?status=completed").json()["total"] == 6
    first = admin.get("/api/v1/repairs?page_size=2&page=1").json()
    second = admin.get("/api/v1/repairs?page_size=2&page=2").json()
    assert len(first["items"]) == 2
    assert {row["id"] for row in first["items"]}.isdisjoint(row["id"] for row in second["items"])
    assert admin.get("/api/v1/repairs?q=SH-DEMO0001").json()["total"] == 1
    assert admin.get("/api/v1/repairs?q=%25").json()["total"] == 0
