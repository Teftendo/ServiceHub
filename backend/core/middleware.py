"""Same-origin JSON mutations, persistent rate limits and security headers."""

import hashlib
import time

from fastapi import Request
from fastapi.responses import JSONResponse
from sqlalchemy import delete
from sqlalchemy.dialects.sqlite import insert
from sqlalchemy.exc import SQLAlchemyError
from starlette.concurrency import run_in_threadpool

from backend.models import RateLimit


class BodyLimitMiddleware:
    """Bound JSON mutation bodies before any parser buffers a chunked request."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if (
            scope["type"] != "http"
            or not scope["path"].startswith("/api/")
            or scope["method"] not in {"POST", "PUT", "PATCH", "DELETE"}
        ):
            return await self.app(scope, receive, send)
        body = bytearray()
        while True:
            part = await receive()
            if part["type"] == "http.disconnect":
                return
            body.extend(part.get("body", b""))
            if len(body) > 32768:
                response = JSONResponse(
                    {"detail": "Request body is too large."},
                    status_code=413,
                    headers={"Cache-Control": "no-store"},
                )
                return await response(scope, receive, send)
            if not part.get("more_body", False):
                break
        delivered = False

        async def replay():
            nonlocal delivered
            if not delivered:
                delivered = True
                return {"type": "http.request", "body": bytes(body), "more_body": False}
            return await receive()

        await self.app(scope, replay, send)


def rate_limit(database, scope: str, identity: str, limit: int, window: int) -> bool:
    current = int(time.time())
    key = hashlib.sha256(f"{scope}:{identity}:{current // window}".encode()).hexdigest()
    with database.session_factory.begin() as session:
        session.execute(delete(RateLimit).where(RateLimit.expires_at < current))
        statement = insert(RateLimit).values(key=key, count=1, expires_at=current + window)
        statement = statement.on_conflict_do_update(
            index_elements=[RateLimit.key], set_={"count": RateLimit.count + 1}
        ).returning(RateLimit.count)
        count = session.scalar(statement)
    return count <= limit


async def security_headers(request: Request, call_next):
    if request.url.path.startswith("/api/") and request.method in {
        "POST",
        "PUT",
        "PATCH",
        "DELETE",
    }:
        origin = request.headers.get("origin")
        expected = str(request.base_url).rstrip("/")
        if (
            request.headers.get("x-servicehub-request") != "1"
            or request.headers.get("sec-fetch-site") == "cross-site"
            or (origin is not None and origin != expected)
        ):
            return JSONResponse(
                {"detail": "A same-origin application request is required."}, status_code=403
            )
        if request.headers.get("content-type", "").split(";")[0].strip() != "application/json":
            return JSONResponse({"detail": "Use application/json."}, status_code=415)

    limits = {
        ("POST", "/api/v1/auth/login"): ("login", request.app.state.settings.login_limit, 300),
        ("POST", "/api/v1/public/requests"): (
            "request",
            request.app.state.settings.request_limit,
            600,
        ),
    }
    limits[("POST", "/api/v1/auth/demo")] = limits[("POST", "/api/v1/auth/login")]
    rule = limits.get((request.method, request.url.path))
    if rule:
        scope, count, window = rule
        identity = request.client.host if request.client else "unknown"
        try:
            allowed = await run_in_threadpool(
                rate_limit, request.app.state.database, scope, identity, count, window
            )
        except SQLAlchemyError:
            return JSONResponse(
                {"detail": "The database is temporarily unavailable."},
                status_code=503,
                headers={"Cache-Control": "no-store"},
            )
        if not allowed:
            return JSONResponse(
                {"detail": "Too many attempts. Try again later."},
                status_code=429,
                headers={"Retry-After": str(window), "Cache-Control": "no-store"},
            )
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
    if request.url.path.startswith("/api/"):
        response.headers["Cache-Control"] = "no-store"
    if request.url.path not in {"/docs", "/redoc"}:
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self'; "
            "connect-src 'self'; font-src 'self'; object-src 'none'; base-uri 'none'; "
            "frame-ancestors 'none'; form-action 'self'"
        )
    return response
