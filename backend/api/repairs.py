"""Staff operations; technicians can access only their assigned repairs."""

import secrets
from typing import Literal

from fastapi import APIRouter, HTTPException, Query
from sqlalchemy import func, select

from backend.api.dependencies import DB, Admin, Auth
from backend.models import Customer, Repair, RepairComment, RepairItem, RepairPart
from backend.repositories.repairs import filtered_repairs, get_repair
from backend.schemas.domain import (
    Category,
    CommentInput,
    ItemInput,
    RepairCreate,
    RepairDetailsInput,
    RepairUpdate,
    Status,
    StatusInput,
    VersionInput,
)
from backend.services.dashboard import dashboard_data
from backend.services.finance import assert_quote_open
from backend.services.repairs import (
    audit,
    change_status,
    create_staff_repair,
    edit_repair_details,
    ensure_version,
    record_change,
    repair_detail,
    repair_summary,
    touch,
    validate_assignee,
)

router = APIRouter(tags=["Repairs"])


@router.get("/repairs")
def repairs(
    db: DB,
    auth: Auth,
    q: str = Query(default="", max_length=100),
    status: Status | None = None,
    assignee: int | None = Query(default=None, gt=0),
    category: Category | None = None,
    unassigned: bool = False,
    sort: Literal[
        "newest", "oldest", "updated", "reference", "customer", "cost_asc", "cost_desc"
    ] = "newest",
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=15, ge=1, le=50),
):
    statement = filtered_repairs(auth.user, q.strip(), status, assignee)
    if unassigned and assignee is not None:
        raise HTTPException(422, "Choose an employee or unassigned, not both.")
    if unassigned:
        statement = statement.where(Repair.assigned_to_id.is_(None))
    if category:
        statement = statement.where(Repair.category == category)
    count = db.scalar(select(func.count()).select_from(statement.order_by(None).subquery()))
    parts_cost = (
        select(func.coalesce(func.sum(RepairPart.quantity * RepairPart.sale_price_cents), 0))
        .where(RepairPart.repair_id == Repair.id, RepairPart.state.in_(["reserved", "used"]))
        .correlate(Repair)
        .scalar_subquery()
    )
    cost = (
        select(func.coalesce(func.sum(RepairItem.quantity * RepairItem.unit_price_cents), 0))
        .where(RepairItem.repair_id == Repair.id)
        .correlate(Repair)
        .scalar_subquery()
    ) + parts_cost
    if sort == "customer" and not q.strip():
        statement = statement.join(Customer)
    order = {
        "newest": Repair.created_at.desc(),
        "oldest": Repair.created_at,
        "updated": Repair.updated_at.desc(),
        "reference": Repair.reference,
        "customer": func.lower(Customer.name),
        "cost_asc": cost,
        "cost_desc": cost.desc(),
    }[sort]
    rows = db.scalars(
        statement.order_by(order, Repair.id.desc()).offset((page - 1) * page_size).limit(page_size)
    ).all()
    return {
        "items": [repair_summary(row) for row in rows],
        "total": count,
        "page": page,
        "page_size": page_size,
    }


@router.get("/dashboard")
def dashboard(db: DB, auth: Auth, days: int = Query(default=30, ge=7, le=90)):
    return dashboard_data(db, auth.user, days)


@router.post("/repairs", status_code=201)
def create(data: RepairCreate, db: DB, auth: Admin):
    return repair_detail(create_staff_repair(db, data, auth.user))


@router.patch("/repairs/{repair_id}/details")
def edit_details(repair_id: int, data: RepairDetailsInput, db: DB, auth: Admin):
    return repair_detail(
        edit_repair_details(db, get_repair(db, repair_id, auth.user), data, auth.user)
    )


@router.get("/repairs/{repair_id}")
def detail(repair_id: int, db: DB, auth: Auth):
    return repair_detail(get_repair(db, repair_id, auth.user))


@router.patch("/repairs/{repair_id}/status")
def status(repair_id: int, data: StatusInput, db: DB, auth: Auth):
    repair = get_repair(db, repair_id, auth.user)
    change_status(db, repair, data, auth.user)
    return repair_detail(repair)


@router.patch("/repairs/{repair_id}")
def update(repair_id: int, data: RepairUpdate, db: DB, auth: Auth):
    repair = get_repair(db, repair_id, auth.user)
    ensure_version(repair, data.version)
    changes = {}
    if data.assigned_to_id != repair.assigned_to_id:
        if auth.user.role != "admin":
            raise HTTPException(403, "Only administrators can assign repairs.")
        validate_assignee(db, data.assigned_to_id)
        changes["assigned_to_id"] = {"before": repair.assigned_to_id, "after": data.assigned_to_id}
        repair.assigned_to_id = data.assigned_to_id
    if repair.internal_notes != data.internal_notes:
        changes["internal_notes"] = {"before": repair.internal_notes, "after": data.internal_notes}
        repair.internal_notes = data.internal_notes
    if not changes:
        return repair_detail(repair)
    touch(repair)
    record_change(db, repair, auth.user, "repair.updated", changes)
    audit(db, auth.user, "repair.updated", "repair", repair.id)
    db.commit()
    db.expire(repair, ["assignee", "changes"])
    return repair_detail(repair)


@router.post("/repairs/{repair_id}/items", status_code=201)
def add_item(repair_id: int, data: ItemInput, db: DB, auth: Auth):
    repair = get_repair(db, repair_id, auth.user)
    ensure_version(repair, data.version)
    assert_quote_open(db, repair.id)
    if repair.status in {"completed", "cancelled"}:
        raise HTTPException(409, "Finalized repairs cannot change their estimate.")
    repair.items.append(RepairItem(**data.model_dump(exclude={"version"})))
    record_change(db, repair, auth.user, "repair.item_added", data.model_dump(exclude={"version"}))
    touch(repair)
    audit(db, auth.user, "repair.item_added", "repair", repair.id)
    db.commit()
    return repair_detail(repair)


@router.delete("/repairs/{repair_id}/items/{item_id}")
def remove_item(repair_id: int, item_id: int, db: DB, auth: Auth, version: int = Query(ge=1)):
    repair = get_repair(db, repair_id, auth.user)
    ensure_version(repair, version)
    assert_quote_open(db, repair.id)
    if repair.status in {"completed", "cancelled"}:
        raise HTTPException(409, "Finalized repairs cannot change their estimate.")
    item = next((item for item in repair.items if item.id == item_id), None)
    if item is None:
        raise HTTPException(404, "Estimate item not found.")
    repair.items.remove(item)
    record_change(
        db,
        repair,
        auth.user,
        "repair.item_removed",
        {
            "description": item.description,
            "quantity": item.quantity,
            "unit_price_cents": item.unit_price_cents,
        },
    )
    touch(repair)
    audit(db, auth.user, "repair.item_removed", "repair", repair.id)
    db.commit()
    return repair_detail(repair)


@router.patch("/repairs/{repair_id}/items/{item_id}")
def edit_item(repair_id: int, item_id: int, data: ItemInput, db: DB, auth: Auth):
    repair = get_repair(db, repair_id, auth.user)
    ensure_version(repair, data.version)
    assert_quote_open(db, repair.id)
    if repair.status in {"completed", "cancelled"}:
        raise HTTPException(409, "Finalized repairs cannot change their estimate.")
    item = next((item for item in repair.items if item.id == item_id), None)
    if item is None:
        raise HTTPException(404, "Estimate item not found.")
    changes = {}
    for field, value in data.model_dump(exclude={"version"}).items():
        old = getattr(item, field)
        if old != value:
            changes[field] = {"before": old, "after": value}
            setattr(item, field, value)
    if changes:
        touch(repair)
        record_change(db, repair, auth.user, "repair.item_updated", changes)
        audit(db, auth.user, "repair.item_updated", "repair", repair.id)
        db.commit()
    return repair_detail(repair)


@router.post("/repairs/{repair_id}/comments", status_code=201)
def comment(repair_id: int, data: CommentInput, db: DB, auth: Auth):
    repair = get_repair(db, repair_id, auth.user)
    ensure_version(repair, data.version)
    repair.comments.append(
        RepairComment(author_id=auth.user_id, visibility=data.visibility, body=data.body)
    )
    touch(repair)
    record_change(db, repair, auth.user, "repair.comment_added", {"visibility": data.visibility})
    audit(db, auth.user, "repair.comment_added", "repair", repair.id)
    db.commit()
    db.expire(repair, ["comments", "changes"])
    return repair_detail(repair)


@router.post("/repairs/{repair_id}/tracking-link")
def replace_link(repair_id: int, data: VersionInput, db: DB, auth: Auth):
    repair = get_repair(db, repair_id, auth.user)
    ensure_version(repair, data.version)
    repair.tracking_token = secrets.token_urlsafe(32)
    # A retired intake idempotency key must not disclose the replacement link.
    repair.request_fingerprint = None
    touch(repair)
    record_change(db, repair, auth.user, "repair.tracking_link_replaced")
    audit(db, auth.user, "repair.tracking_link_replaced", "repair", repair.id)
    db.commit()
    return repair_detail(repair)
