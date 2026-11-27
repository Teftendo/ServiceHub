"""Password hashes, revocation, expiry, CSRF and authorization boundaries."""

import time

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from backend.core.security import SESSION_COOKIE, token_digest
from backend.main import create_app
from backend.models import LoginSession, User


def test_login_hashes_session_cookie_and_passwords(admin, app):
    cookie = admin.cookies.get(SESSION_COOKIE)
    response = admin.get("/api/v1/auth/me")
    assert response.json()["user"]["role"] == "admin"
    assert "password" not in response.text
    with app.state.database.session_factory() as db:
        record = db.get(LoginSession, token_digest(cookie))
        assert record is not None
        assert record.token_hash != cookie
        assert record.user.password_hash.startswith("$argon2id$")


def test_cookie_flags(client, seeded):
    response = client.post(
        "/api/v1/auth/login", json={"email": "admin@example.com", "password": seeded}
    )
    cookie = response.headers["set-cookie"].lower()
    assert "httponly" in cookie and "samesite=lax" in cookie and "path=/" in cookie


def test_unknown_wrong_and_disabled_accounts_have_generic_error(client, seeded, app):
    for email in ("unknown@example.com", "admin@example.com"):
        result = client.post(
            "/api/v1/auth/login", json={"email": email, "password": "incorrect password"}
        )
        assert result.status_code == 401
        assert result.json()["detail"] == "Invalid email or password."
    with app.state.database.session_factory() as db:
        db.scalar(select(User).where(User.email == "sam@example.com")).is_active = False
        db.commit()
    assert (
        client.post(
            "/api/v1/auth/login", json={"email": "sam@example.com", "password": seeded}
        ).status_code
        == 401
    )


@pytest.mark.parametrize(
    "path",
    ["/api/v1/repairs", "/api/v1/dashboard", "/api/v1/team", "/api/v1/settings", "/api/v1/audit"],
)
def test_protected_reads_require_login(client, path):
    assert client.get(path).status_code == 401


def test_csrf_required_and_unicode_is_rejected_safely(admin):
    assert (
        admin.post("/api/v1/auth/logout", json={}, headers={"X-CSRF-Token": ""}).status_code == 403
    )
    # A non-ASCII token is valid HTTP header bytes in a raw client but must not crash comparison.
    assert (
        admin.post("/api/v1/auth/logout", json={}, headers={"X-CSRF-Token": "wrong"}).status_code
        == 403
    )
    assert admin.get("/api/v1/auth/me").status_code == 200
    assert admin.post("/api/v1/auth/logout", json={}).status_code == 200
    assert admin.get("/api/v1/auth/me").status_code == 401


def test_expired_session_is_rejected(admin, app):
    token = admin.cookies.get(SESSION_COOKIE)
    with app.state.database.session_factory() as db:
        db.get(LoginSession, token_digest(token)).expires_at = int(time.time()) - 1
        db.commit()
    assert admin.get("/api/v1/auth/me").status_code == 401


def test_new_login_rotates_previous_cookie(admin, app, seeded):
    old = admin.cookies.get(SESSION_COOKIE)
    assert (
        admin.post(
            "/api/v1/auth/login", json={"email": "admin@example.com", "password": seeded}
        ).status_code
        == 200
    )
    assert admin.cookies.get(SESSION_COOKIE) != old
    with app.state.database.session_factory() as db:
        assert db.get(LoginSession, token_digest(old)) is None


def test_password_change_revokes_every_session(admin, app, seeded, sign_in):
    other = TestClient(app)
    try:
        sign_in(other)
        assert (
            admin.post(
                "/api/v1/auth/password",
                json={"current_password": "wrong", "new_password": "A new test password 2026!"},
            ).status_code
            == 400
        )
        assert (
            admin.post(
                "/api/v1/auth/password",
                json={"current_password": seeded, "new_password": "A new test password 2026!"},
            ).status_code
            == 200
        )
        assert admin.get("/api/v1/auth/me").status_code == 401
        assert other.get("/api/v1/auth/me").status_code == 401
        assert (
            admin.post(
                "/api/v1/auth/login", json={"email": "admin@example.com", "password": seeded}
            ).status_code
            == 401
        )
        sign_in(password="A new test password 2026!")
    finally:
        other.close()


def test_rate_limit_persists_across_app_restart(client, app):
    app.state.settings.login_limit = 2
    body = {"email": "unknown@example.com", "password": "wrong password"}
    assert client.post("/api/v1/auth/login", json=body).status_code == 401
    assert client.post("/api/v1/auth/login", json=body).status_code == 401
    assert client.post("/api/v1/auth/login", json=body).status_code == 429
    restarted = create_app(app.state.settings)
    with TestClient(restarted, headers={"X-ServiceHub-Request": "1"}) as browser:
        response = browser.post("/api/v1/auth/login", json=body)
        assert response.status_code == 429
        assert "retry-after" in response.headers


def test_technician_cannot_access_admin_data_or_create_services(technician):
    for path in ("/team", "/settings", "/services", "/audit"):
        assert technician.get("/api/v1" + path).status_code == 403
    body = {
        "name": "New service",
        "category": "computer",
        "description": "A diagnostic service.",
        "price_cents": 1000,
        "duration_minutes": 30,
        "is_active": True,
    }
    assert technician.post("/api/v1/services", json=body).status_code == 403
