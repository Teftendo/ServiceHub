"""Administrator-only service catalogue, team, settings and audit records."""

from fastapi import APIRouter, HTTPException, Query
from sqlalchemy import delete, func, select
from sqlalchemy.exc import IntegrityError

from backend.api.auth import user_view
from backend.api.dependencies import DB, Admin, Auth
from backend.api.public import service_view, settings_view
from backend.core.security import hash_password
from backend.models import AuditLog, LoginSession, Part, Repair, Service, User, WorkshopSettings
from backend.schemas.domain import ServiceInput, SettingsInput, UserCreate, UserUpdate
from backend.services.repairs import audit

router = APIRouter(tags=["Administration"])


def commit_unique(db):
    try:
        db.commit()
    except IntegrityError as error:
        db.rollback()
        raise HTTPException(409, "A record with that name or email already exists.") from error


def validate_viewer_role(db, role):
    if role == "viewer" and not db.get(WorkshopSettings, 1).is_demo:
        raise HTTPException(409, "Viewer accounts are limited to demonstration data.")


@router.get("/services")
def services(db: DB, auth: Admin):
    return [service_view(item) for item in db.scalars(select(Service).order_by(Service.id))]


@router.post("/services", status_code=201)
def add_service(data: ServiceInput, db: DB, auth: Admin):
    item = Service(**data.model_dump())
    db.add(item)
    try:
        db.flush()
    except IntegrityError as error:
        db.rollback()
        raise HTTPException(409, "A service with that name already exists.") from error
    audit(db, auth.user, "service.created", "service", item.id)
    commit_unique(db)
    return service_view(item)


@router.put("/services/{service_id}")
def edit_service(service_id: int, data: ServiceInput, db: DB, auth: Admin):
    item = db.get(Service, service_id)
    if item is None:
        raise HTTPException(404, "Service not found.")
    for key, value in data.model_dump().items():
        setattr(item, key, value)
    audit(db, auth.user, "service.updated", "service", item.id)
    commit_unique(db)
    return service_view(item)


@router.get("/team")
def team(db: DB, auth: Admin):
    return [user_view(person) for person in db.scalars(select(User).order_by(User.id))]


@router.get("/assignees")
def assignees(db: DB, auth: Auth):
    query = select(User).where(User.is_active.is_(True))
    if auth.user.role == "viewer":
        return []
    if auth.user.role == "technician":
        query = query.where(User.id == auth.user_id)
    return [{"id": user.id, "name": user.name} for user in db.scalars(query.order_by(User.name))]


@router.post("/team", status_code=201)
def add_user(data: UserCreate, db: DB, auth: Admin):
    validate_viewer_role(db, data.role)
    person = User(
        name=data.name,
        email=str(data.email).lower(),
        role=data.role,
        password_hash=hash_password(data.password),
    )
    db.add(person)
    try:
        db.flush()
    except IntegrityError as error:
        db.rollback()
        raise HTTPException(409, "That email is already registered.") from error
    audit(db, auth.user, "user.created", "user", person.id)
    db.commit()
    return user_view(person)


@router.patch("/team/{user_id}")
def edit_user(user_id: int, data: UserUpdate, db: DB, auth: Admin):
    person = db.get(User, user_id)
    if person is None:
        raise HTTPException(404, "Employee not found.")
    if user_id == auth.user_id:
        raise HTTPException(409, "You cannot change your own role or access.")
    validate_viewer_role(db, data.role)
    person.role = data.role
    person.is_active = data.is_active
    db.execute(delete(LoginSession).where(LoginSession.user_id == user_id))
    audit(db, auth.user, "user.access_changed", "user", user_id)
    db.commit()
    return user_view(person)


@router.get("/settings")
def settings(db: DB, auth: Admin):
    return settings_view(db.get(WorkshopSettings, 1))


@router.put("/settings")
def edit_settings(data: SettingsInput, db: DB, auth: Admin):
    record = db.get(WorkshopSettings, 1)
    if data.currency != record.currency:
        used = (
            db.scalar(select(func.count()).select_from(Service))
            + db.scalar(select(func.count()).select_from(Repair))
            + db.scalar(select(func.count()).select_from(Part))
        )
        if used:
            raise HTTPException(
                409, "Currency can only change before adding services, repairs or parts."
            )
    for key, value in data.model_dump().items():
        setattr(record, key, str(value) if key == "email" else value)
    audit(db, auth.user, "settings.updated", "settings", 1)
    db.commit()
    return settings_view(record)


@router.get("/audit")
def audit_entries(db: DB, auth: Admin, page: int = Query(default=1, ge=1)):
    rows = db.scalars(
        select(AuditLog).order_by(AuditLog.id.desc()).offset((page - 1) * 30).limit(30)
    )
    return {
        "items": [
            {
                "id": item.id,
                "action": item.action,
                "entity_type": item.entity_type,
                "entity_id": item.entity_id,
                "actor": item.actor.name
                if item.actor
                else ("Public request" if item.action == "repair.requested" else "System"),
                "created_at": item.created_at,
            }
            for item in rows
        ],
        "total": db.scalar(select(func.count()).select_from(AuditLog)),
        "page": page,
    }
