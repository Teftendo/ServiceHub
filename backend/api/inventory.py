"""Administrator inventory and supplier endpoints; repair actions retain assignment checks."""

import time
from typing import Literal

from fastapi import APIRouter, Query
from sqlalchemy import func, select

from backend.api.dependencies import DB, Admin, Auth, Read
from backend.models import Part, StockMovement, Supplier, WorkshopSettings
from backend.repositories.inventory import movements_query, page_result, part_order, parts_query
from backend.repositories.repairs import get_repair
from backend.schemas.domain import Category
from backend.schemas.inventory import (
    MovementKind,
    PartCreate,
    PartUpdate,
    RepairPartAction,
    ReserveInput,
    StockInput,
    SupplierInput,
    SupplierUpdate,
)
from backend.services.inventory import (
    check_version,
    create_part,
    edit_part,
    get_part,
    get_supplier,
    manual_stock,
    movement_view,
    part_view,
    repair_part_action,
    reserve_part,
    supplier_view,
)
from backend.services.repairs import audit, repair_detail

router = APIRouter(tags=["Inventory"])
PartSort = Literal[
    "name", "sku", "newest", "available_asc", "available_desc", "price_asc", "price_desc"
]
ActiveFilter = Literal["active", "archived", "all"]


@router.get("/inventory/dashboard")
def dashboard(db: DB, auth: Read):
    available = Part.on_hand - Part.reserved

    def count(*conditions):
        return db.scalar(select(func.count()).select_from(Part).where(*conditions))

    return {
        "total_units": db.scalar(select(func.coalesce(func.sum(Part.on_hand), 0))),
        "total_skus": count(),
        "reserved_units": db.scalar(select(func.coalesce(func.sum(Part.reserved), 0))),
        "stock_value_cents": db.scalar(
            select(func.coalesce(func.sum(Part.on_hand * Part.purchase_price_cents), 0))
        ),
        "low_stock": count(
            Part.is_active.is_(True), available > 0, available <= Part.minimum_stock
        ),
        "out_of_stock": count(Part.is_active.is_(True), available == 0),
        "currency": db.get(WorkshopSettings, 1).currency,
    }


@router.get("/inventory/parts")
def parts(
    db: DB,
    auth: Read,
    q: str = Query(default="", max_length=100),
    category: Category | None = None,
    availability: Literal["in_stock", "low", "out"] | None = None,
    active: ActiveFilter = "active",
    supplier_id: int | None = Query(default=None, gt=0),
    sort: PartSort = "name",
    page: int = Query(default=1, ge=1, le=1000000),
    page_size: int = Query(default=15, ge=1, le=50),
):
    statement = parts_query(q.strip(), category, availability, active, supplier_id)
    return page_result(
        db, statement.order_by(part_order(sort), Part.id), page, page_size, part_view
    )


@router.post("/inventory/parts", status_code=201)
def add_part(data: PartCreate, db: DB, auth: Admin):
    return part_view(create_part(db, data, auth.user))


@router.get("/inventory/parts/{part_id}")
def part_detail(part_id: int, db: DB, auth: Read):
    return part_view(get_part(db, part_id))


@router.patch("/inventory/parts/{part_id}")
def update_part(part_id: int, data: PartUpdate, db: DB, auth: Admin):
    return part_view(edit_part(db, get_part(db, part_id), data, auth.user))


@router.post("/inventory/parts/{part_id}/movements")
def stock(part_id: int, data: StockInput, db: DB, auth: Admin):
    return part_view(manual_stock(db, get_part(db, part_id), data, auth.user))


@router.get("/inventory/movements")
def movements(
    db: DB,
    auth: Read,
    part_id: int | None = Query(default=None, gt=0),
    supplier_id: int | None = Query(default=None, gt=0),
    repair_id: int | None = Query(default=None, gt=0),
    kind: MovementKind | None = None,
    incoming: bool = False,
    q: str = Query(default="", max_length=100),
    sort: Literal["newest", "oldest"] = "newest",
    page: int = Query(default=1, ge=1, le=1000000),
    page_size: int = Query(default=20, ge=1, le=50),
):
    statement = movements_query(part_id, supplier_id, repair_id, kind, q.strip())
    if incoming:
        statement = statement.where(StockMovement.kind.in_(["opening", "receipt"]))
    order = StockMovement.id.desc() if sort == "newest" else StockMovement.id
    return page_result(db, statement.order_by(order), page, page_size, movement_view)


@router.get("/inventory/suppliers")
def suppliers(
    db: DB,
    auth: Read,
    q: str = Query(default="", max_length=100),
    active: ActiveFilter = "active",
    sort: Literal["name", "newest"] = "name",
    page: int = Query(default=1, ge=1, le=1000000),
    page_size: int = Query(default=15, ge=1, le=50),
):
    statement = select(Supplier)
    if q.strip():
        statement = statement.where(
            Supplier.name.contains(q.strip(), autoescape=True)
            | Supplier.contact_name.contains(q.strip(), autoescape=True)
            | Supplier.email.contains(q.strip(), autoescape=True)
        )
    if active != "all":
        statement = statement.where(Supplier.is_active.is_(active == "active"))
    order = func.lower(Supplier.name) if sort == "name" else Supplier.created_at.desc()
    return page_result(db, statement.order_by(order, Supplier.id), page, page_size, supplier_view)


@router.post("/inventory/suppliers", status_code=201)
def add_supplier(data: SupplierInput, db: DB, auth: Admin):
    supplier = Supplier(**data.model_dump(mode="json"))
    db.add(supplier)
    db.flush()
    audit(db, auth.user, "supplier.created", "supplier", supplier.id)
    db.commit()
    return supplier_view(supplier)


@router.get("/inventory/suppliers/{supplier_id}")
def supplier_detail(supplier_id: int, db: DB, auth: Read):
    supplier = get_supplier(db, supplier_id)
    return {
        **supplier_view(supplier),
        "part_count": db.scalar(
            select(func.count()).select_from(
                parts_query(active="all", supplier_id=supplier_id).subquery()
            )
        ),
        "receipt_count": db.scalar(
            select(func.count())
            .select_from(StockMovement)
            .where(
                StockMovement.supplier_id == supplier_id,
                StockMovement.kind.in_(["opening", "receipt"]),
            )
        ),
    }


@router.patch("/inventory/suppliers/{supplier_id}")
def update_supplier(supplier_id: int, data: SupplierUpdate, db: DB, auth: Admin):
    supplier = get_supplier(db, supplier_id)
    check_version(supplier, data.version)
    for field, value in data.model_dump(mode="json", exclude={"version"}).items():
        setattr(supplier, field, value)
    supplier.version += 1
    supplier.updated_at = int(time.time())
    audit(db, auth.user, "supplier.updated", "supplier", supplier.id)
    db.commit()
    return supplier_view(supplier)


@router.get("/repairs/{repair_id}/available-parts")
def available_parts(
    repair_id: int,
    db: DB,
    auth: Auth,
    q: str = Query(default="", max_length=100),
    category: Category | None = None,
    page: int = Query(default=1, ge=1, le=1000000),
    page_size: int = Query(default=15, ge=1, le=50),
):
    get_repair(db, repair_id, auth.user)
    statement = parts_query(q.strip(), category).order_by(func.lower(Part.name), Part.id)
    return page_result(db, statement, page, page_size, lambda row: part_view(row, private=False))


@router.post("/repairs/{repair_id}/parts", status_code=201)
def reserve(repair_id: int, data: ReserveInput, db: DB, auth: Auth):
    repair = get_repair(db, repair_id, auth.user)
    return repair_detail(reserve_part(db, repair, data, auth.user))


@router.post("/repairs/{repair_id}/parts/{allocation_id}/actions")
def part_action(repair_id: int, allocation_id: int, data: RepairPartAction, db: DB, auth: Auth):
    repair = get_repair(db, repair_id, auth.user)
    return repair_detail(repair_part_action(db, repair, allocation_id, data, auth.user))
