"""Read-only demonstration viewer permissions and account provisioning."""

import sys

import pytest
from sqlalchemy import func, select

from backend import cli
from backend.core.security import hash_password, verify_password
from backend.models import Repair, User, WorkshopSettings

VIEWER_EMAIL = "viewer@example.com"


@pytest.fixture
def viewer(client, app, seeded, sign_in):
    with app.state.database.session_factory() as db:
        db.add(
            User(
                name="Demo Viewer",
                email=VIEWER_EMAIL,
                role="viewer",
                password_hash=hash_password(seeded),
            )
        )
        db.commit()
    sign_in(email=VIEWER_EMAIL)
    return client


def test_viewer_can_read_only_the_demonstration_management_views(viewer, app):
    paths = [
        "/api/v1/dashboard",
        "/api/v1/repairs",
        "/api/v1/customers",
        "/api/v1/inventory/dashboard",
        "/api/v1/inventory/parts",
        "/api/v1/inventory/movements",
        "/api/v1/finances/dashboard",
        "/api/v1/finances/invoices",
    ]
    for path in paths:
        assert viewer.get(path).status_code == 200, path
    with app.state.database.session_factory() as db:
        repair_count = db.scalar(select(func.count()).select_from(Repair))
    assert viewer.get("/api/v1/repairs").json()["total"] == repair_count
    invoice = viewer.get("/api/v1/finances/invoices").json()["items"][0]
    assert viewer.get(f"/api/v1/finances/invoices/{invoice['id']}").status_code == 200
    assert viewer.get(f"/api/v1/finances/invoices/{invoice['id']}/pdf").status_code == 200


@pytest.mark.parametrize(
    ("method", "path"),
    [
        ("post", "/api/v1/repairs"),
        ("patch", "/api/v1/repairs/1/status"),
        ("post", "/api/v1/customers"),
        ("post", "/api/v1/inventory/parts"),
        ("post", "/api/v1/finances/invoices"),
        ("post", "/api/v1/auth/password"),
        ("post", "/api/v1/team"),
        ("put", "/api/v1/settings"),
    ],
)
def test_viewer_cannot_change_protected_data(viewer, app, method, path):
    with app.state.database.session_factory() as db:
        before = db.scalar(select(func.count()).select_from(User))
    response = getattr(viewer, method)(path, json={})
    assert response.status_code == 403
    assert response.json()["detail"] == "Viewer access is read-only."
    with app.state.database.session_factory() as db:
        assert db.scalar(select(func.count()).select_from(User)) == before


def test_viewer_cannot_write_through_public_request_endpoint(viewer):
    response = viewer.post(
        "/api/v1/public/requests",
        json={
            "customer_name": "Demo Customer",
            "email": "customer@example.com",
            "device": "Demo laptop",
            "issue": "Does not start",
        },
    )
    assert response.status_code == 403
    assert response.json()["detail"] == "Viewer access is read-only."


@pytest.mark.parametrize(
    "path", ["/api/v1/team", "/api/v1/settings", "/api/v1/audit", "/api/v1/services"]
)
def test_viewer_cannot_read_administration_endpoints(viewer, path):
    assert viewer.get(path).status_code == 403


def test_viewer_session_stops_when_database_is_no_longer_demo(viewer, app):
    with app.state.database.session_factory() as db:
        db.get(WorkshopSettings, 1).is_demo = False
        db.commit()
    assert viewer.get("/api/v1/auth/me").status_code == 401


def test_cli_creates_password_prompted_viewer_only_in_demo_database(
    app, seeded, monkeypatch, capsys
):
    answers = iter([VIEWER_EMAIL, "Demo Viewer"])
    passwords = iter([seeded, seeded])
    monkeypatch.setattr(sys, "argv", ["backend.cli", "create-viewer"])
    monkeypatch.setattr("builtins.input", lambda _prompt: next(answers))
    monkeypatch.setattr("getpass.getpass", lambda _prompt: next(passwords))
    cli.main()
    with app.state.database.session_factory() as db:
        person = db.scalar(select(User).where(User.email == VIEWER_EMAIL))
        assert person.role == "viewer"
        assert person.password_hash != seeded
        assert verify_password(person.password_hash, seeded)
    assert "Read-only demo viewer created" in capsys.readouterr().out
