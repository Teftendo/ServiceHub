"""The clean setup and password recovery commands never require preset credentials."""

import sys

import pytest
from sqlalchemy import func, select

from backend import cli
from backend.core.security import verify_password
from backend.models import LoginSession, User


def test_create_admin_and_local_password_reset(client, app, monkeypatch):
    answers = iter(["owner@example.com", "Workshop Owner"])
    monkeypatch.setattr("builtins.input", lambda _prompt: next(answers))
    monkeypatch.setattr(cli, "read_password", lambda *args: "Operator chosen password!")
    monkeypatch.setattr(sys, "argv", ["servicehub", "create-admin"])
    cli.main()
    with app.state.database.session_factory() as db:
        person = db.scalar(select(User))
        assert person.email == "owner@example.com"
        assert verify_password(person.password_hash, "Operator chosen password!")
    result = client.post(
        "/api/v1/auth/login",
        json={"email": "owner@example.com", "password": "Operator chosen password!"},
    )
    assert result.status_code == 200
    monkeypatch.setattr("builtins.input", lambda _prompt: "owner@example.com")
    monkeypatch.setattr(cli, "read_password", lambda *args: "A different chosen password!")
    monkeypatch.setattr(sys, "argv", ["servicehub", "reset-password"])
    cli.main()
    with app.state.database.session_factory() as db:
        assert db.scalar(select(func.count()).select_from(LoginSession)) == 0
        assert verify_password(
            db.scalar(select(User)).password_hash, "A different chosen password!"
        )
    assert client.get("/api/v1/auth/me").status_code == 401


def test_password_prompt_rejects_short_and_mismatching_values(monkeypatch):
    monkeypatch.setattr(cli.getpass, "getpass", lambda _prompt: "short")
    with pytest.raises(ValueError, match="12 and 128"):
        cli.read_password()
    answers = iter(["Long enough password!", "Different password!"])
    monkeypatch.setattr(cli.getpass, "getpass", lambda _prompt: next(answers))
    with pytest.raises(ValueError, match="do not match"):
        cli.read_password()
