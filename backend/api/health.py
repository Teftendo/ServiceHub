"""Readiness probe that actually queries SQLite on every request."""

import logging
from typing import Annotated

from fastapi import APIRouter, Depends, Response, status
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from backend.database import get_session
from backend.schemas.health import HealthResponse

logger = logging.getLogger(__name__)
router = APIRouter(tags=["Health"])


@router.get(
    "/health",
    response_model=HealthResponse,
    responses={503: {"model": HealthResponse, "description": "SQLite is unavailable"}},
)
def health(
    response: Response,
    session: Annotated[Session, Depends(get_session)],
) -> HealthResponse:
    response.headers["Cache-Control"] = "no-store"
    try:
        session.execute(text("SELECT 1"))
        session.execute(text("SELECT id FROM settings WHERE id = 1"))
    except SQLAlchemyError:
        logger.exception("Database health check failed")
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
        return HealthResponse(status="error", database="unavailable")
    return HealthResponse(status="ok", database="connected")
