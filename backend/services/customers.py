"""Customer edits and the affected order history commit together."""

import time

from fastapi import HTTPException
from sqlalchemy import select

from backend.models import Repair
from backend.services.repairs import audit, record_change, touch


def customer_view(customer):
    return {
        field: getattr(customer, field)
        for field in ("id", "name", "email", "phone", "created_at", "updated_at", "version")
    }


def edit_customer(db, customer, data, user):
    if customer.version != data.version:
        raise HTTPException(409, "This customer changed in another session. Reload and try again.")
    changes = {}
    for field in ("name", "email", "phone"):
        value = str(data.email).lower() if field == "email" else getattr(data, field)
        old = getattr(customer, field)
        if old != value:
            changes[field] = {"before": old, "after": value}
            setattr(customer, field, value)
    if changes:
        customer.version += 1
        customer.updated_at = int(time.time())
        for repair in db.scalars(select(Repair).where(Repair.customer_id == customer.id)):
            record_change(db, repair, user, "customer.updated", changes)
            touch(repair)
        audit(db, user, "customer.updated", "customer", customer.id)
        db.commit()
    return customer
