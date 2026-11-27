"""Isolated migrated databases and independent browser cookies for every test."""

from uuid import uuid4

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient

from backend.core.config import PROJECT_ROOT, Settings
from backend.main import create_app
from scripts.seed_demo import seed

TEST_PASSWORD = "Test fixture password 2026!"


@pytest.fixture
def app(tmp_path, monkeypatch):
    url = f"sqlite:///{(tmp_path / 'test.db').as_posix()}"
    monkeypatch.setenv("SERVICEHUB_DATABASE_URL", url)
    command.upgrade(Config(str(PROJECT_ROOT / "alembic.ini")), "head")
    settings = Settings(
        _env_file=None,
        database_url=url,
        allowed_hosts=["testserver", "localhost", "127.0.0.1"],
        login_limit=1000,
        request_limit=1000,
    )
    return create_app(settings)


@pytest.fixture
def client(app):
    with TestClient(app, headers={"X-ServiceHub-Request": "1"}) as browser:
        yield browser


@pytest.fixture
def seeded(client, app):
    with app.state.database.session_factory() as db:
        assert seed(db, TEST_PASSWORD)
    return TEST_PASSWORD


@pytest.fixture
def sign_in(client, seeded):
    def login(browser=client, email="admin@example.com", password=seeded):
        response = browser.post(
            "/api/v1/auth/login",
            json={"email": email, "password": password},
            headers={"X-ServiceHub-Request": "1"},
        )
        assert response.status_code == 200, response.text
        browser.headers.update(
            {"X-CSRF-Token": response.json()["csrf_token"], "X-ServiceHub-Request": "1"}
        )
        return response.json()

    return login


@pytest.fixture
def admin(client, sign_in):
    sign_in()
    return client


@pytest.fixture
def technician(client, sign_in):
    sign_in(email="jamie@example.com")
    return client


@pytest.fixture
def request_data():
    return {
        "request_key": str(uuid4()),
        "name": "Test Customer",
        "email": "customer@example.com",
        "phone": "+1 202-555-0199",
        "category": "smartphone",
        "device": "Test smartphone",
        "issue": "The display does not respond to touch.",
        "service_id": None,
        "consent": True,
    }
