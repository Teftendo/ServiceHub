"""Authentication, CSRF and role checks enforced on the server."""

import secrets
import time
from typing import Annotated

from fastapi import Depends, HTTPException, Request
from sqlalchemy.orm import Session

from backend.core.security import SESSION_COOKIE, token_digest
from backend.database import get_session
from backend.models import LoginSession

DB = Annotated[Session, Depends(get_session)]


def current_session(request: Request, db: DB) -> LoginSession:
    token = request.cookies.get(SESSION_COOKIE, "")
    record = db.get(LoginSession, token_digest(token)) if token else None
    if record is None or record.expires_at <= int(time.time()) or not record.user.is_active:
        raise HTTPException(401, "Sign in to continue.")
    if request.method in {"POST", "PUT", "PATCH", "DELETE"}:
        supplied = request.headers.get("x-csrf-token", "")
        if not secrets.compare_digest(supplied.encode(), record.csrf_token.encode()):
            raise HTTPException(403, "Invalid CSRF token. Refresh the page and try again.")
    return record


Auth = Annotated[LoginSession, Depends(current_session)]


def administrator(auth: Auth) -> LoginSession:
    if auth.user.role != "admin":
        raise HTTPException(403, "Administrator access is required.")
    return auth


Admin = Annotated[LoginSession, Depends(administrator)]
