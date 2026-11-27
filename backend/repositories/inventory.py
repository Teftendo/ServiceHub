"""Shared inventory filters and deterministic server-side ordering."""

from sqlalchemy import String, cast, func, or_, select
from sqlalchemy.orm import joinedload

from backend.models import Part, StockMovement


def parts_query(q="", category=None, availability=None, active="active", supplier_id=None):
    statement = select(Part).options(joinedload(Part.supplier))
    if q:
        statement = statement.where(
            or_(
                Part.sku.contains(q, autoescape=True),
                Part.name.contains(q, autoescape=True),
                Part.description.contains(q, autoescape=True),
                cast(Part.compatible_models, String).contains(q, autoescape=True),
            )
        )
    if category:
        statement = statement.where(Part.category == category)
    if active != "all":
        statement = statement.where(Part.is_active.is_(active == "active"))
    available = Part.on_hand - Part.reserved
    if availability == "out":
        statement = statement.where(available == 0)
    elif availability == "low":
        statement = statement.where(available > 0, available <= Part.minimum_stock)
    elif availability == "in_stock":
        statement = statement.where(available > Part.minimum_stock)
    if supplier_id:
        supplied = select(StockMovement.part_id).where(
            StockMovement.supplier_id == supplier_id,
            StockMovement.kind.in_(["opening", "receipt"]),
        )
        statement = statement.where(or_(Part.supplier_id == supplier_id, Part.id.in_(supplied)))
    return statement


def part_order(sort):
    return {
        "name": func.lower(Part.name),
        "sku": Part.sku,
        "newest": Part.created_at.desc(),
        "available_asc": Part.on_hand - Part.reserved,
        "available_desc": (Part.on_hand - Part.reserved).desc(),
        "price_asc": Part.sale_price_cents,
        "price_desc": Part.sale_price_cents.desc(),
    }[sort]


def movements_query(part_id=None, supplier_id=None, repair_id=None, kind=None, q=""):
    statement = select(StockMovement).options(
        joinedload(StockMovement.actor),
        joinedload(StockMovement.supplier),
        joinedload(StockMovement.repair),
    )
    for field, value in (
        ("part_id", part_id),
        ("supplier_id", supplier_id),
        ("repair_id", repair_id),
        ("kind", kind),
    ):
        if value is not None:
            statement = statement.where(getattr(StockMovement, field) == value)
    if q:
        statement = statement.where(
            or_(
                StockMovement.sku.contains(q, autoescape=True),
                StockMovement.name.contains(q, autoescape=True),
                StockMovement.reason.contains(q, autoescape=True),
            )
        )
    return statement


def page_result(db, statement, page, page_size, serializer):
    total = db.scalar(select(func.count()).select_from(statement.order_by(None).subquery()))
    rows = db.scalars(statement.offset((page - 1) * page_size).limit(page_size)).all()
    return {
        "items": [serializer(row) for row in rows],
        "total": total,
        "page": page,
        "page_size": page_size,
    }
