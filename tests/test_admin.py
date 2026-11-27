"""Administration changes are persisted and protected by employee roles."""

from fastapi.testclient import TestClient


def test_service_creation_edit_and_archive_reflect_in_public_catalogue(admin):
    body = {
        "name": "Board repair",
        "category": "electronics",
        "description": "Component-level repair after diagnosis.",
        "price_cents": 7500,
        "duration_minutes": 120,
        "is_active": True,
    }
    result = admin.post("/api/v1/services", json=body)
    assert result.status_code == 201
    row = result.json()
    assert any(item["id"] == row["id"] for item in admin.get("/api/v1/public/services").json())
    assert admin.post("/api/v1/services", json=body).status_code == 409
    result = admin.put(
        f"/api/v1/services/{row['id']}", json={**body, "is_active": False, "price_cents": 7900}
    )
    assert result.status_code == 200
    assert all(item["id"] != row["id"] for item in admin.get("/api/v1/public/services").json())


def test_creating_disabling_and_changing_roles_revokes_sessions(admin, app, sign_in):
    body = {
        "name": "New technician",
        "email": "new@example.com",
        "role": "technician",
        "password": "  Unique test account password!  ",
    }
    response = admin.post("/api/v1/team", json=body)
    assert response.status_code == 201
    person = response.json()
    assert "password_hash" not in person
    assert admin.post("/api/v1/team", json=body).status_code == 409
    employee = TestClient(app)
    try:
        sign_in(employee, email=body["email"], password=body["password"])
        assert (
            admin.patch(
                f"/api/v1/team/{person['id']}", json={"role": "technician", "is_active": False}
            ).status_code
            == 200
        )
        assert employee.get("/api/v1/auth/me").status_code == 401
        assert (
            employee.post(
                "/api/v1/auth/login", json={"email": body["email"], "password": body["password"]}
            ).status_code
            == 401
        )
    finally:
        employee.close()
    own = admin.get("/api/v1/auth/me").json()["user"]["id"]
    assert (
        admin.patch(
            f"/api/v1/team/{own}", json={"role": "technician", "is_active": False}
        ).status_code
        == 409
    )


def test_settings_persist_and_currency_cannot_relabel_existing_prices(admin):
    settings = admin.get("/api/v1/settings").json()
    assert (
        admin.put("/api/v1/settings", json={**settings, "name": "Updated workshop"}).status_code
        == 200
    )
    assert admin.get("/api/v1/public/settings").json()["name"] == "Updated workshop"
    assert admin.put("/api/v1/settings", json={**settings, "currency": "USD"}).status_code == 409


def test_audit_contains_real_actions_without_credentials(admin):
    response = admin.get("/api/v1/audit")
    assert response.status_code == 200
    actions = {row["action"] for row in response.json()["items"]}
    assert {"demo.seeded", "auth.login"} <= actions
    assert "password" not in response.text and "csrf_token" not in response.text
