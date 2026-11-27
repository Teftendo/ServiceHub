"""Demo entry safety and populated SQLite upgrade preservation."""

import sqlite3
from contextlib import closing

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import select

from backend.core.config import PROJECT_ROOT, Settings
from backend.core.security import hash_password
from backend.database import Database
from backend.models import LoginSession, User, WorkshopSettings
from scripts.seed_demo import seed


def test_populated_finance_upgrade_preserves_every_row(tmp_path, monkeypatch):
    path = tmp_path / "populated.db"
    monkeypatch.setenv("SERVICEHUB_DATABASE_URL", f"sqlite:///{path.as_posix()}")
    config = Config(str(PROJECT_ROOT / "alembic.ini"))
    command.upgrade(config, "0004_finance")
    database = Database(Settings(_env_file=None).database_url)
    with database.session_factory() as db:
        seed(db, "Synthetic regression password!")
        db.add(
            LoginSession(
                token_hash="a" * 64, user_id=1, csrf_token="fixture", expires_at=4102444800
            )
        )
        db.commit()
    database.dispose()
    with closing(sqlite3.connect(path)) as db:
        tables = [
            name
            for (name,) in db.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name!='alembic_version'"
            )
        ]
        before = {
            name: db.execute(f'SELECT * FROM "{name}" ORDER BY 1').fetchall() for name in tables
        }
    command.upgrade(config, "head")
    command.upgrade(config, "head")
    command.check(config)
    with closing(sqlite3.connect(path)) as db:
        assert db.execute("SELECT version_num FROM alembic_version").fetchone() == ("0005_viewer",)
        assert db.execute("PRAGMA foreign_key_check").fetchall() == []
        for name, rows in before.items():
            assert db.execute(f'SELECT * FROM "{name}" ORDER BY 1').fetchall() == rows, name
    database = Database(Settings(_env_file=None).database_url)
    with database.engine.connect() as db:
        assert db.exec_driver_sql("PRAGMA foreign_keys").scalar() == 1
    database.dispose()


@pytest.fixture
def demo_account(client, app, seeded):
    with app.state.database.session_factory() as db:
        db.add(
            User(
                name="Demo Viewer",
                email="viewer@example.com",
                role="viewer",
                password_hash=hash_password(seeded),
            )
        )
        db.commit()
    return client


def test_demo_disabled_by_default(demo_account):
    assert demo_account.get("/api/v1/auth/demo").json() == {"enabled": False}
    assert demo_account.post("/api/v1/auth/demo", json={}).status_code == 404


@pytest.mark.parametrize("invalid", ["normal_database", "inactive", "admin", "missing"])
def test_demo_rejects_ineligible_account(demo_account, app, invalid):
    app.state.settings.demo_login_enabled = True
    with app.state.database.session_factory() as db:
        user = db.scalar(select(User).where(User.email == "viewer@example.com"))
        if invalid == "normal_database":
            db.get(WorkshopSettings, 1).is_demo = False
        elif invalid == "inactive":
            user.is_active = False
        elif invalid == "admin":
            user.role = "admin"
        else:
            app.state.settings.demo_viewer_email = "missing@example.com"
        db.commit()
    assert demo_account.get("/api/v1/auth/demo").json() == {"enabled": False}
    assert demo_account.post("/api/v1/auth/demo", json={}).status_code == 404


def test_demo_session_csrf_logout_and_disable(demo_account, app):
    app.state.settings.demo_login_enabled = True
    assert demo_account.get("/api/v1/auth/demo").json() == {"enabled": True}
    assert demo_account.get("/api/v1/auth/me").status_code == 401
    for headers in [
        {"Origin": "https://foreign.example"},
        {"Sec-Fetch-Site": "cross-site"},
        {"X-ServiceHub-Request": ""},
    ]:
        assert demo_account.post("/api/v1/auth/demo", json={}, headers=headers).status_code == 403
    assert (
        demo_account.post(
            "/api/v1/auth/demo", content="", headers={"Content-Type": "text/plain"}
        ).status_code
        == 415
    )
    result = demo_account.post("/api/v1/auth/demo", json={})
    assert result.status_code == 200
    assert result.json()["user"]["role"] == "viewer"
    assert "password" not in result.text
    assert "httponly" in result.headers["set-cookie"].lower()
    assert demo_account.get("/api/v1/dashboard").status_code == 200
    assert demo_account.post("/api/v1/auth/password", json={}).status_code == 403
    assert demo_account.post("/api/v1/auth/logout", json={}).status_code == 403
    demo_account.headers["X-CSRF-Token"] = result.json()["csrf_token"]
    assert demo_account.post("/api/v1/auth/logout", json={}).status_code == 200
    app.state.settings.demo_login_enabled = False
    assert demo_account.post("/api/v1/auth/demo", json={}).status_code == 404


def test_demo_login_is_rate_limited(demo_account, app):
    app.state.settings.demo_login_enabled = True
    app.state.settings.login_limit = 1
    assert demo_account.post("/api/v1/auth/demo", json={}).status_code == 200
    assert demo_account.post("/api/v1/auth/demo", json={}).status_code == 429


def test_demo_session_blocks_every_protected_mutation(demo_account, app):
    import re

    app.state.settings.demo_login_enabled = True
    response = demo_account.post("/api/v1/auth/demo", json={})
    demo_account.headers["X-CSRF-Token"] = response.json()["csrf_token"]
    path = app.state.database.engine.url.database

    def snapshot():
        with closing(sqlite3.connect(path)) as db:
            tables = [
                name for (name,) in db.execute("SELECT name FROM sqlite_master WHERE type='table'")
            ]
            return {
                name: db.execute(f'SELECT * FROM "{name}" ORDER BY 1').fetchall() for name in tables
            }

    before = snapshot()
    checked = 0
    for route, operations in app.openapi()["paths"].items():
        if route in {
            "/api/v1/auth/login",
            "/api/v1/auth/demo",
            "/api/v1/auth/logout",
            "/api/v1/public/requests",
        }:
            continue
        for method in operations:
            if method not in {"post", "put", "patch", "delete"}:
                continue
            concrete = re.sub(r"\{[^}]+\}", "1", route)
            response = demo_account.request(
                method.upper(), concrete, json={}, params={"version": 1}
            )
            assert response.status_code == 403, (method, route, response.text)
            checked += 1
    assert checked == 35
    assert snapshot() == before
