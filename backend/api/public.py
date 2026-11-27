"""Public catalogue, intake and privacy-limited token tracking."""

from typing import Annotated

from fastapi import APIRouter, Header, HTTPException
from sqlalchemy import select

from backend.api.dependencies import DB, NoViewerWrite
from backend.models import Repair, Service, WorkshopSettings
from backend.schemas.domain import Category, RequestInput
from backend.services.repairs import create_request, total_cents

router = APIRouter(prefix="/public", tags=["Public website"])


def service_view(service):
    return {
        "id": service.id,
        "name": service.name,
        "category": service.category,
        "description": service.description,
        "price_cents": service.price_cents,
        "duration_minutes": service.duration_minutes,
        "is_active": service.is_active,
    }


def settings_view(settings):
    return {
        key: getattr(settings, key)
        for key in (
            "name",
            "tagline",
            "email",
            "phone",
            "address",
            "opening_hours",
            "currency",
            "is_demo",
        )
    }


@router.get("/settings")
def workshop(db: DB):
    return settings_view(db.get(WorkshopSettings, 1))


@router.get("/services")
def services(db: DB, category: Category | None = None):
    statement = (
        select(Service).where(Service.is_active.is_(True)).order_by(Service.category, Service.id)
    )
    if category:
        statement = statement.where(Service.category == category)
    return [service_view(service) for service in db.scalars(statement)]


@router.post("/requests", status_code=201)
def request_repair(data: RequestInput, db: DB, _viewer_guard: NoViewerWrite):
    repair = create_request(db, data)
    return {
        "reference": repair.reference,
        "tracking_path": "/track#" + repair.tracking_token,
        "status": repair.status,
    }


@router.get("/track")
def track(
    db: DB, token: Annotated[str, Header(alias="X-Tracking-Token", min_length=32, max_length=64)]
):
    repair = db.scalar(select(Repair).where(Repair.tracking_token == token))
    if repair is None:
        raise HTTPException(404, "Tracking link not found.")
    return {
        "reference": repair.reference,
        "device": repair.device,
        "status": repair.status,
        "total_cents": total_cents(repair),
        "currency": repair.currency,
        "created_at": repair.created_at,
        "updated_at": repair.updated_at,
        "history": [
            {"status": item.to_status, "created_at": item.created_at} for item in repair.history
        ],
        "comments": [
            {"body": comment.body, "created_at": comment.created_at, "author": "Workshop"}
            for comment in repair.comments
            if comment.visibility == "public"
        ],
    }
