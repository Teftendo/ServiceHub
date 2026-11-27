"""Intake is persisted atomically, retries are idempotent and tracking omits PII."""

from concurrent.futures import ThreadPoolExecutor

import pytest
from sqlalchemy import func, select

from backend.models import Customer, Repair, Service
from backend.schemas.domain import RequestInput
from backend.services.repairs import create_request


def test_clean_database_has_no_fake_data(client):
    assert client.get("/api/v1/public/services").json() == []
    assert client.get("/api/v1/public/settings").json()["is_demo"] is False


def test_seed_catalogue_and_category_filter(client, seeded):
    rows = client.get("/api/v1/public/services").json()
    assert len(rows) == 10
    selected = client.get("/api/v1/public/services?category=console").json()
    assert len(selected) == 2 and all(row["category"] == "console" for row in selected)


def test_public_request_persists_customer_order_history_and_private_tracking(
    client, app, request_data
):
    response = client.post("/api/v1/public/requests", json=request_data)
    assert response.status_code == 201
    received = response.json()
    with app.state.database.session_factory() as db:
        repair = db.scalar(select(Repair))
        assert repair.customer.email == request_data["email"]
        assert repair.status == "received"
        assert len(repair.history) == 1
        assert repair.history[0].to_status == "received"
        assert repair.issue == request_data["issue"]
    token = received["tracking_path"].split("#")[1]
    tracking = client.get("/api/v1/public/track", headers={"X-Tracking-Token": token})
    assert tracking.status_code == 200
    assert tracking.json()["reference"] == received["reference"]
    for private in (
        "customer",
        "email",
        "phone",
        "internal_notes",
        request_data["email"],
        request_data["name"],
    ):
        assert private not in tracking.json()
    assert request_data["email"] not in tracking.text
    assert request_data["phone"] not in tracking.text
    assert (
        client.get("/api/v1/public/track", headers={"X-Tracking-Token": "x" * 43}).status_code
        == 404
    )


def test_retry_does_not_duplicate_customer_or_order(client, app, request_data):
    first = client.post("/api/v1/public/requests", json=request_data)
    second = client.post("/api/v1/public/requests", json=request_data)
    assert first.json() == second.json()
    with app.state.database.session_factory() as db:
        assert db.scalar(select(func.count()).select_from(Repair)) == 1
        assert db.scalar(select(func.count()).select_from(Customer)) == 1
    altered = {**request_data, "device": "Another device"}
    assert client.post("/api/v1/public/requests", json=altered).status_code == 409


def test_concurrent_duplicate_requests_are_serialized(client, app, request_data):
    data = RequestInput(**request_data)

    def worker():
        with app.state.database.session_factory() as db:
            db.connection(execution_options={"sqlite_begin_mode": "IMMEDIATE"})
            return create_request(db, data).id

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda _: worker(), range(2)))
    assert results[0] == results[1]
    with app.state.database.session_factory() as db:
        assert db.scalar(select(func.count()).select_from(Repair)) == 1


def test_archived_service_or_category_mismatch_does_not_partially_save(
    client, seeded, app, request_data
):
    with app.state.database.session_factory() as db:
        service = db.get(Service, 1)
        service.is_active = False
        db.commit()
        count = db.scalar(select(func.count()).select_from(Customer))
    body = {**request_data, "service_id": 1}
    assert client.post("/api/v1/public/requests", json=body).status_code == 422
    assert client.post("/api/v1/public/requests", json={**body, "service_id": 3}).status_code == 422
    with app.state.database.session_factory() as db:
        assert db.scalar(select(func.count()).select_from(Customer)) == count


@pytest.mark.parametrize(
    "changes",
    [
        {"consent": False},
        {"issue": "short"},
        {"email": "invalid"},
        {"device": ""},
        {"role": "admin"},
        {"service_id": 1.5},
    ],
)
def test_invalid_intake_is_rejected(client, request_data, changes):
    assert (
        client.post("/api/v1/public/requests", json={**request_data, **changes}).status_code == 422
    )


def test_request_rate_limit(client, app, request_data):
    app.state.settings.request_limit = 1
    assert client.post("/api/v1/public/requests", json=request_data).status_code == 201
    assert client.post("/api/v1/public/requests", json=request_data).status_code == 429
