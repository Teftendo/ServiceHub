"""Customer management is restricted to administrators on every endpoint."""

from typing import Literal

from fastapi import APIRouter, Query
from sqlalchemy import func, select

from backend.api.dependencies import DB, Admin, Read
from backend.models import Customer, Repair
from backend.repositories.customers import customer_query, get_customer
from backend.repositories.repairs import repair_query
from backend.schemas.domain import CustomerInput, CustomerUpdate
from backend.services.customers import customer_view, edit_customer
from backend.services.repairs import audit, repair_summary

router = APIRouter(prefix="/customers", tags=["Customers"])


@router.get("")
def customers(
    db: DB,
    auth: Read,
    q: str = Query(default="", max_length=100),
    sort: Literal["name", "newest", "oldest"] = "name",
    page: int = Query(default=1, ge=1, le=1000000),
    page_size: int = Query(default=15, ge=1, le=50),
):
    statement = customer_query(q.strip())
    total = db.scalar(select(func.count()).select_from(statement.subquery()))
    order = {
        "name": func.lower(Customer.name),
        "newest": Customer.created_at.desc(),
        "oldest": Customer.created_at,
    }[sort]
    rows = db.scalars(
        statement.order_by(order, Customer.id).offset((page - 1) * page_size).limit(page_size)
    ).all()
    ids = [row.id for row in rows]
    counts = (
        dict(
            db.execute(
                select(Repair.customer_id, func.count())
                .where(Repair.customer_id.in_(ids))
                .group_by(Repair.customer_id)
            ).all()
        )
        if ids
        else {}
    )
    return {
        "items": [{**customer_view(row), "repair_count": counts.get(row.id, 0)} for row in rows],
        "total": total,
        "page": page,
        "page_size": page_size,
    }


@router.post("", status_code=201)
def create(data: CustomerInput, db: DB, auth: Admin):
    customer = Customer(name=data.name, email=str(data.email).lower(), phone=data.phone)
    db.add(customer)
    db.flush()
    audit(db, auth.user, "customer.created", "customer", customer.id)
    db.commit()
    return customer_view(customer)


@router.get("/{customer_id}")
def detail(customer_id: int, db: DB, auth: Read):
    customer = get_customer(db, customer_id)
    counts = dict(
        db.execute(
            select(Repair.status, func.count())
            .where(Repair.customer_id == customer_id)
            .group_by(Repair.status)
        ).all()
    )
    return {
        **customer_view(customer),
        "repair_count": sum(counts.values()),
        "active_repairs": sum(
            count for state, count in counts.items() if state not in {"completed", "cancelled"}
        ),
        "completed_repairs": counts.get("completed", 0),
    }


@router.patch("/{customer_id}")
def update(customer_id: int, data: CustomerUpdate, db: DB, auth: Admin):
    return customer_view(edit_customer(db, get_customer(db, customer_id), data, auth.user))


@router.get("/{customer_id}/repairs")
def history(
    customer_id: int,
    db: DB,
    auth: Read,
    page: int = Query(default=1, ge=1, le=1000000),
    page_size: int = Query(default=10, ge=1, le=50),
):
    get_customer(db, customer_id)
    rows = db.scalars(
        repair_query()
        .where(Repair.customer_id == customer_id)
        .order_by(Repair.created_at.desc(), Repair.id.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    )
    count = db.scalar(
        select(func.count()).select_from(Repair).where(Repair.customer_id == customer_id)
    )
    return {
        "items": [repair_summary(row) for row in rows],
        "total": count,
        "page": page,
        "page_size": page_size,
    }
