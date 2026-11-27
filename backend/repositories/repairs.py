"""Authorized, eager-loaded repair queries shared by API services."""

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import joinedload, selectinload

from backend.models import Customer, Repair, RepairChange, RepairComment, RepairHistory


def repair_query():
    return select(Repair).options(
        joinedload(Repair.customer),
        joinedload(Repair.service),
        joinedload(Repair.assignee),
        selectinload(Repair.items),
        selectinload(Repair.parts),
        selectinload(Repair.history).joinedload(RepairHistory.actor),
        selectinload(Repair.comments).joinedload(RepairComment.author),
        selectinload(Repair.changes).joinedload(RepairChange.actor),
    )


def visible_repairs(user):
    statement = repair_query()
    if user.role == "technician":
        statement = statement.where(Repair.assigned_to_id == user.id)
    return statement


def get_repair(db, repair_id: int, user):
    repair = db.scalar(visible_repairs(user).where(Repair.id == repair_id))
    if repair is None:
        raise HTTPException(404, "Repair not found.")
    return repair


def filtered_repairs(user, search: str, status: str | None, assignee: int | None):
    statement = visible_repairs(user)
    if search:
        statement = statement.join(Customer).where(
            Repair.reference.contains(search, autoescape=True)
            | Repair.device.contains(search, autoescape=True)
            | Customer.name.contains(search, autoescape=True)
            | Customer.email.contains(search, autoescape=True)
        )
    if status:
        statement = statement.where(Repair.status == status)
    if assignee is not None:
        statement = statement.where(Repair.assigned_to_id == assignee)
    return statement
