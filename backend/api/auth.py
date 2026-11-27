"""Employee authentication with opaque, revocable server-side sessions."""

import secrets
import time

from fastapi import APIRouter, HTTPException, Request, Response
from sqlalchemy import delete, select

from backend.api.dependencies import DB, Auth
from backend.core.security import (
    DUMMY_HASH,
    SESSION_COOKIE,
    hash_password,
    hasher,
    token_digest,
    verify_password,
)
from backend.models import LoginSession, User
from backend.schemas.domain import LoginInput, PasswordInput
from backend.services.repairs import audit

router = APIRouter(prefix="/auth", tags=["Authentication"])


def user_view(user):
    return {
        "id": user.id,
        "name": user.name,
        "email": user.email,
        "role": user.role,
        "is_active": user.is_active,
    }


@router.post("/login")
def login(data: LoginInput, request: Request, response: Response, db: DB):
    user = db.scalar(select(User).where(User.email == str(data.email).lower()))
    valid = verify_password(user.password_hash if user else DUMMY_HASH, data.password)
    if not valid or user is None or not user.is_active:
        raise HTTPException(401, "Invalid email or password.")
    if hasher.check_needs_rehash(user.password_hash):
        user.password_hash = hash_password(data.password)
    current = int(time.time())
    old_token = request.cookies.get(SESSION_COOKIE)
    if old_token:
        db.execute(delete(LoginSession).where(LoginSession.token_hash == token_digest(old_token)))
    db.execute(delete(LoginSession).where(LoginSession.expires_at <= current))
    token = secrets.token_urlsafe(32)
    seconds = request.app.state.settings.session_hours * 3600
    record = LoginSession(
        token_hash=token_digest(token),
        csrf_token=secrets.token_urlsafe(32),
        user=user,
        expires_at=current + seconds,
    )
    db.add(record)
    audit(db, user, "auth.login", "user", user.id)
    db.commit()
    response.set_cookie(
        SESSION_COOKIE,
        token,
        max_age=seconds,
        httponly=True,
        secure=request.app.state.settings.cookie_secure,
        samesite="lax",
        path="/",
    )
    return {"user": user_view(user), "csrf_token": record.csrf_token}


@router.get("/me")
def me(auth: Auth):
    return {"user": user_view(auth.user), "csrf_token": auth.csrf_token}


@router.post("/logout")
def logout(response: Response, db: DB, auth: Auth):
    audit(db, auth.user, "auth.logout", "user", auth.user_id)
    db.delete(auth)
    db.commit()
    response.delete_cookie(SESSION_COOKIE, path="/")
    return {"message": "Signed out."}


@router.post("/password")
def change_password(data: PasswordInput, response: Response, db: DB, auth: Auth):
    if not verify_password(auth.user.password_hash, data.current_password):
        raise HTTPException(400, "The current password is incorrect.")
    auth.user.password_hash = hash_password(data.new_password)
    audit(db, auth.user, "auth.password_changed", "user", auth.user_id)
    db.execute(delete(LoginSession).where(LoginSession.user_id == auth.user_id))
    db.commit()
    response.delete_cookie(SESSION_COOKIE, path="/")
    return {"message": "Password changed. Sign in again."}
