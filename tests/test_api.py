"""HTTP surface, private files, validation and same-origin boundaries."""

import pytest

from backend import APP_NAME


def test_health_checks_database(client):
    response = client.get("/api/v1/health")
    assert response.status_code == 200
    assert response.json() == {
        "status": "ok",
        "database": "connected",
        "name": APP_NAME,
    }
    assert response.headers["cache-control"] == "no-store"


@pytest.mark.parametrize("path", ["/", "/request", "/track", "/login", "/staff", "/docs", "/redoc"])
def test_pages_are_served(client, path):
    response = client.get(path)
    assert response.status_code == 200
    assert "text/html" in response.headers["content-type"]


@pytest.mark.parametrize(
    "path",
    [
        "/static/css/main.css",
        "/static/js/common.js",
        "/static/js/staff.js",
        "/static/assets/favicon.svg",
    ],
)
def test_static_assets(client, path):
    assert client.get(path).status_code == 200


@pytest.mark.parametrize(
    "path",
    [
        "/.env",
        "/servicehub.env",
        "/backend/main.py",
        "/data/servicehub.db",
        "/static/%2e%2e/.env",
        "/static/%2e%2e/backend/main.py",
    ],
)
def test_private_files_are_not_served(client, path):
    assert client.get(path).status_code == 404


def test_schema_and_security_headers(client):
    schema = client.get("/openapi.json").json()
    assert schema["info"]["version"] == "unversioned"
    assert "/api/v1/auth/login" in schema["paths"]
    parameters = schema["paths"]["/api/v1/auth/login"]["post"]["parameters"]
    assert any(item["name"] == "X-ServiceHub-Request" and item["required"] for item in parameters)
    response = client.get("/")
    assert response.headers["x-frame-options"] == "DENY"
    assert response.headers["referrer-policy"] == "no-referrer"
    assert "script-src 'self'" in response.headers["content-security-policy"]


def test_cross_origin_and_plain_form_posts_are_rejected(client):
    body = {"email": "admin@example.com", "password": "Not a valid password"}
    assert (
        client.post(
            "/api/v1/auth/login", json=body, headers={"Origin": "https://evil.example"}
        ).status_code
        == 403
    )
    assert (
        client.post(
            "/api/v1/auth/login", json=body, headers={"X-ServiceHub-Request": ""}
        ).status_code
        == 403
    )
    assert client.post("/api/v1/auth/login", data=body).status_code == 415
    assert client.get("/", headers={"Host": "evil.example"}).status_code == 400


def test_request_size_limit(client):
    response = client.post(
        "/api/v1/public/requests",
        content='{"issue":"' + "x" * 33000 + '"}',
        headers={"Content-Type": "application/json"},
    )
    assert response.status_code == 413


def test_chunked_body_is_also_limited(client):
    def chunks():
        yield b'{"issue":"'
        yield b"x" * 20000
        yield b"x" * 20000
        yield b'"}'

    response = client.post(
        "/api/v1/public/requests", content=chunks(), headers={"Content-Type": "application/json"}
    )
    assert response.status_code == 413


def test_validation_responses_do_not_echo_passwords(client):
    password = "Sensitive input " * 20
    response = client.post(
        "/api/v1/auth/login", json={"email": "admin@example.com", "password": password}
    )
    assert response.status_code == 422
    assert "Sensitive input" not in response.text
