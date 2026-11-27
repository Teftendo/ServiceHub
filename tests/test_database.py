"""Foreign-key enforcement, persistence and refusal to use uninitialized files."""

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import inspect, select, text
from sqlalchemy.exc import IntegrityError

from backend.core.config import Settings
from backend.main import create_app
from backend.models import Customer, Repair, Service, User
from scripts.seed_demo import seed


def test_schema_has_all_relations_and_foreign_keys(client, app):
    inspector = inspect(app.state.database.engine)
    assert {
        "users",
        "sessions",
        "customers",
        "repairs",
        "repair_history",
        "repair_items",
        "suppliers",
        "parts",
        "repair_parts",
        "stock_movements",
        "invoices",
        "payments",
        "expenses",
        "expense_changes",
        "repair_comments",
        "repair_changes",
        "services",
        "settings",
        "audit_logs",
        "rate_limits",
        "alembic_version",
    } == set(inspector.get_table_names())
    assert {key["referred_table"] for key in inspector.get_foreign_keys("repairs")} == {
        "customers",
        "users",
        "services",
    }
    with app.state.database.session_factory() as db:
        assert db.scalar(text("PRAGMA foreign_keys")) == 1
        with pytest.raises(IntegrityError):
            db.execute(
                text(
                    "INSERT INTO sessions (token_hash,user_id,csrf_token,created_at,expires_at) "
                    "VALUES ('a',999,'b',1,2)"
                )
            )


def test_uncommitted_changes_roll_back_and_committed_data_survives_reconnect(client, app):
    with app.state.database.session_factory() as db:
        db.add(Customer(name="Persisted", email="persisted@example.com", phone=""))
        db.commit()
    with app.state.database.session_factory() as db:
        db.add(Customer(name="Rolled back", email="rollback@example.com", phone=""))
        db.flush()
    app.state.database.dispose()
    with app.state.database.session_factory() as db:
        assert [row.name for row in db.scalars(select(Customer))] == ["Persisted"]


def test_startup_requires_migrations(tmp_path):
    settings = Settings(
        _env_file=None, database_url=f"sqlite:///{(tmp_path / 'uninitialized.db').as_posix()}"
    )
    with pytest.raises(RuntimeError, match="init-db"), TestClient(create_app(settings)):
        pass


def test_seed_is_opt_in_idempotent_and_does_not_overwrite_real_data(client, app, seeded):
    with app.state.database.session_factory() as db:
        assert seed(db, seeded) is False
        assert len(db.scalars(select(Service)).all()) == 10
        assert len(db.scalars(select(Repair)).all()) == 16
        assert len(db.scalars(select(User)).all()) == 3


def test_seed_refuses_a_populated_non_demo_database(client, app):
    with app.state.database.session_factory() as db:
        db.add(Customer(name="Real business customer", email="real@example.com", phone=""))
        db.commit()
        with pytest.raises(ValueError, match="clean database"):
            seed(db, "Test fixture password 2026!")


def test_real_database_failure_returns_503(client, app):
    path = app.state.database.engine.url.database
    app.state.database.dispose()
    from pathlib import Path

    Path(path).unlink()
    Path(path).mkdir()
    response = client.get("/api/v1/health")
    assert response.status_code == 503
    assert response.json()["database"] == "unavailable"
