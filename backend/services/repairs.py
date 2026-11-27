"""Order creation and the server-enforced repair lifecycle."""

import hashlib
import json
import secrets
import time

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import object_session

from backend.models import (
    AuditLog,
    Customer,
    Repair,
    RepairChange,
    RepairHistory,
    RepairItem,
    Service,
    User,
    WorkshopSettings,
)

TRANSITIONS = {
    "received": ["diagnosing", "cancelled"],
    "diagnosing": ["awaiting_approval", "awaiting_parts", "in_progress", "cancelled"],
    "awaiting_approval": ["in_progress", "awaiting_parts", "cancelled"],
    "awaiting_parts": ["in_progress", "diagnosing", "cancelled"],
    "in_progress": ["testing", "awaiting_parts", "cancelled"],
    "testing": ["ready", "diagnosing"],
    "ready": ["completed", "diagnosing"],
    "completed": [],
    "cancelled": [],
}


def audit(db, user, action, entity_type, entity_id=None):
    db.add(
        AuditLog(
            actor_id=user.id if user else None,
            action=action,
            entity_type=entity_type,
            entity_id=entity_id,
        )
    )


def ensure_version(repair, version):
    if repair.version != version:
        raise HTTPException(409, "This repair changed in another session. Reopen it and try again.")


def touch(repair):
    repair.version += 1
    repair.updated_at = int(time.time())


def create_request(db, data):
    values = data.model_dump(mode="json")
    fingerprint = hashlib.sha256(json.dumps(values, sort_keys=True).encode()).hexdigest()
    existing = db.scalar(select(Repair).where(Repair.request_key == str(data.request_key)))
    if existing:
        if existing.request_fingerprint is None or not secrets.compare_digest(
            existing.request_fingerprint, fingerprint
        ):
            raise HTTPException(409, "This request identifier was already used. Reload the form.")
        return existing
    service = db.get(Service, data.service_id) if data.service_id else None
    if data.service_id and (
        not service or not service.is_active or service.category != data.category
    ):
        raise HTTPException(422, "Choose an available service for the selected device category.")
    customer = Customer(name=data.name, email=str(data.email).lower(), phone=data.phone)
    settings = db.get(WorkshopSettings, 1)
    repair = Repair(
        reference="SH-" + secrets.token_hex(5).upper(),
        customer=customer,
        service=service,
        device=data.device,
        category=data.category,
        issue=data.issue,
        tracking_token=secrets.token_urlsafe(32),
        currency=settings.currency,
        request_key=str(data.request_key),
        request_fingerprint=fingerprint,
        status="received",
        version=1,
    )
    repair.history.append(RepairHistory(to_status="received"))
    if service:
        repair.items.append(
            RepairItem(description=service.name, quantity=1, unit_price_cents=service.price_cents)
        )
    db.add(repair)
    db.flush()
    audit(db, None, "repair.requested", "repair", repair.id)
    record_change(
        db, repair, None, "repair.created", {"status": {"before": None, "after": "received"}}
    )
    db.commit()
    return repair


def change_status(db, repair, data, user):
    ensure_version(repair, data.version)
    if data.status not in TRANSITIONS[repair.status]:
        raise HTTPException(409, "This status transition is not allowed.")
    if data.status == "completed" and any(row.state == "reserved" for row in repair.parts):
        raise HTTPException(
            409, "Use or release every reserved part before completing this repair."
        )
    if data.status == "cancelled":
        from backend.services.inventory import release_for_cancellation

        release_for_cancellation(db, repair, user)
    repair.history.append(
        RepairHistory(actor_id=user.id, from_status=repair.status, to_status=data.status)
    )
    record_change(
        db,
        repair,
        user,
        "repair.status_changed",
        {"status": {"before": repair.status, "after": data.status}},
    )
    repair.status = data.status
    touch(repair)
    audit(db, user, "repair.status_changed", "repair", repair.id)
    db.commit()


def total_cents(repair):
    return labor_cents(repair) + parts_cents(repair)


def labor_cents(repair):
    return sum(item.quantity * item.unit_price_cents for item in repair.items)


def parts_cents(repair):
    return sum(
        row.quantity * row.sale_price_cents
        for row in repair.parts
        if row.state in {"reserved", "used"}
    )


def repair_summary(repair):
    return {
        "id": repair.id,
        "reference": repair.reference,
        "device": repair.device,
        "category": repair.category,
        "status": repair.status,
        "version": repair.version,
        "customer": {
            "id": repair.customer.id,
            "name": repair.customer.name,
            "email": repair.customer.email,
            "phone": repair.customer.phone,
        },
        "assignee": {"id": repair.assignee.id, "name": repair.assignee.name}
        if repair.assignee
        else None,
        "total_cents": total_cents(repair),
        "currency": repair.currency,
        "created_at": repair.created_at,
        "updated_at": repair.updated_at,
    }


def repair_detail(repair):
    from backend.models import Invoice
    from backend.services.inventory import allocation_view

    db = object_session(repair)
    quote_locked = (
        db.scalar(
            select(Invoice.id).where(Invoice.repair_id == repair.id, Invoice.state == "issued")
        )
        is not None
    )

    return {
        **repair_summary(repair),
        "issue": repair.issue,
        "internal_notes": repair.internal_notes,
        "service_id": repair.service_id,
        "labor_total_cents": labor_cents(repair),
        "parts_total_cents": parts_cents(repair),
        "labor_cost_cents": repair.labor_cost_cents,
        "quote_locked": quote_locked,
        "parts": [allocation_view(row) for row in repair.parts],
        "tracking_path": "/track#" + repair.tracking_token,
        "allowed_statuses": TRANSITIONS[repair.status],
        "items": [
            {
                "id": item.id,
                "description": item.description,
                "quantity": item.quantity,
                "unit_price_cents": item.unit_price_cents,
            }
            for item in repair.items
        ],
        "history": [
            {
                "status": entry.to_status,
                "from_status": entry.from_status,
                "created_at": entry.created_at,
                "actor": entry.actor.name if entry.actor else "Public request",
            }
            for entry in repair.history
        ],
        "comments": [
            {
                "id": comment.id,
                "body": comment.body,
                "visibility": comment.visibility,
                "author": comment.author.name if comment.author else "Workshop",
                "created_at": comment.created_at,
            }
            for comment in repair.comments
        ],
        "changes": [
            {
                "id": entry.id,
                "kind": entry.kind,
                "details": entry.details,
                "actor": entry.actor.name if entry.actor else "System",
                "created_at": entry.created_at,
            }
            for entry in repair.changes
        ],
    }


def record_change(db, repair, user, kind, details=None):
    db.add(
        RepairChange(
            repair=repair, actor_id=user.id if user else None, kind=kind, details=details or {}
        )
    )


def validate_assignee(db, assignee_id):
    if assignee_id is None:
        return None
    person = db.get(User, assignee_id)
    if person is None or not person.is_active:
        raise HTTPException(422, "Choose an active employee.")
    return person


def validate_service(db, service_id, category, existing_id=None):
    service = db.get(Service, service_id) if service_id else None
    if service_id and (
        service is None
        or service.category != category
        or not service.is_active
        and service_id != existing_id
    ):
        raise HTTPException(422, "Choose an available service for this device category.")
    return service


def create_staff_repair(db, data, user):
    fingerprint = hashlib.sha256(
        json.dumps(data.model_dump(mode="json"), sort_keys=True).encode()
    ).hexdigest()
    existing = db.scalar(select(Repair).where(Repair.request_key == str(data.request_key)))
    if existing:
        if existing.request_fingerprint is None or not secrets.compare_digest(
            existing.request_fingerprint, fingerprint
        ):
            raise HTTPException(409, "This request identifier was already used.")
        return existing
    service = validate_service(db, data.service_id, data.category)
    assignee = validate_assignee(db, data.assigned_to_id)
    customer = db.get(Customer, data.customer_id) if data.customer_id else None
    if data.customer_id and customer is None:
        raise HTTPException(422, "Choose an existing customer.")
    if data.customer:
        customer = Customer(
            name=data.customer.name,
            email=str(data.customer.email).lower(),
            phone=data.customer.phone,
        )
        db.add(customer)
    repair = Repair(
        reference="SH-" + secrets.token_hex(5).upper(),
        customer=customer,
        service=service,
        assignee=assignee,
        category=data.category,
        device=data.device,
        issue=data.issue,
        internal_notes=data.internal_notes,
        currency=db.get(WorkshopSettings, 1).currency,
        status="received",
        version=1,
        tracking_token=secrets.token_urlsafe(32),
        request_key=str(data.request_key),
        request_fingerprint=fingerprint,
    )
    repair.history.append(RepairHistory(actor_id=user.id, to_status="received"))
    price = (
        data.estimate_cents
        if data.estimate_cents is not None
        else (service.price_cents if service else None)
    )
    if price is not None:
        repair.items.append(
            RepairItem(
                description=service.name if service else "Repair estimate",
                quantity=1,
                unit_price_cents=price,
            )
        )
    db.add(repair)
    db.flush()
    audit(db, user, "repair.created", "repair", repair.id)
    record_change(db, repair, user, "repair.created")
    db.commit()
    return repair


def edit_repair_details(db, repair, data, user):
    ensure_version(repair, data.version)
    customer = db.get(Customer, data.customer_id)
    if customer is None:
        raise HTTPException(422, "Choose an existing customer.")
    validate_service(db, data.service_id, data.category, repair.service_id)
    changes = {}
    for field in ("customer_id", "category", "device", "issue", "service_id"):
        previous = getattr(repair, field)
        value = getattr(data, field)
        if previous != value:
            changes[field] = {"before": previous, "after": value}
            setattr(repair, field, value)
    if "customer_id" in changes:
        repair.tracking_token = secrets.token_urlsafe(32)
        repair.request_fingerprint = None
        record_change(db, repair, user, "repair.tracking_link_replaced")
    if changes:
        touch(repair)
        record_change(db, repair, user, "repair.details_updated", changes)
        audit(db, user, "repair.details_updated", "repair", repair.id)
        db.commit()
        db.expire(repair, ["customer", "service", "changes"])
    return repair
