"""Transactional inventory commands. The caller commits the complete business action."""

import hashlib
import json
import secrets
import time
from uuid import uuid4

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import joinedload

from backend.models import Part, RepairPart, StockMovement, Supplier


def get_part(db, part_id):
    part = db.scalar(select(Part).options(joinedload(Part.supplier)).where(Part.id == part_id))
    if part is None:
        raise HTTPException(404, "Part not found.")
    return part


def get_supplier(db, supplier_id):
    supplier = db.get(Supplier, supplier_id)
    if supplier is None:
        raise HTTPException(404, "Supplier not found.")
    return supplier


def check_version(row, version):
    if row.version != version:
        raise HTTPException(409, "This record changed. Reload the saved data and try again.")


def supplier_view(row):
    return {
        field: getattr(row, field)
        for field in (
            "id",
            "name",
            "contact_name",
            "email",
            "phone",
            "address",
            "notes",
            "is_active",
            "version",
            "created_at",
            "updated_at",
        )
    }


def part_view(row, private=True):
    available = row.on_hand - row.reserved
    result = {
        field: getattr(row, field)
        for field in (
            "id",
            "sku",
            "name",
            "description",
            "category",
            "compatible_models",
            "sale_price_cents",
            "version",
            "is_active",
        )
    }
    result.update(
        available=available,
        availability="out"
        if available == 0
        else "low"
        if available <= row.minimum_stock
        else "in_stock",
    )
    if private:
        result.update(
            {
                field: getattr(row, field)
                for field in (
                    "purchase_price_cents",
                    "on_hand",
                    "reserved",
                    "minimum_stock",
                    "supplier_id",
                    "created_at",
                    "updated_at",
                )
            }
        )
        result["supplier"] = (
            {"id": row.supplier.id, "name": row.supplier.name} if row.supplier else None
        )
    return result


def allocation_view(row):
    return {
        field: getattr(row, field)
        for field in (
            "id",
            "part_id",
            "sku",
            "name",
            "quantity",
            "state",
            "sale_price_cents",
            "created_at",
            "updated_at",
        )
    }


def movement_view(row):
    result = {
        field: getattr(row, field)
        for field in (
            "id",
            "part_id",
            "repair_id",
            "repair_part_id",
            "kind",
            "quantity",
            "delta_on_hand",
            "delta_reserved",
            "on_hand_after",
            "reserved_after",
            "sku",
            "name",
            "purchase_price_cents",
            "sale_price_cents",
            "reason",
            "created_at",
        )
    }
    result["actor"] = row.actor.name if row.actor else "System"
    result["supplier"] = (
        {"id": row.supplier.id, "name": row.supplier.name} if row.supplier else None
    )
    result["repair_reference"] = row.repair.reference if row.repair else None
    return result


def fingerprint(user, operation, entity_id, data):
    values = {
        "actor": user.id,
        "operation": operation,
        "entity": entity_id,
        "data": data.model_dump(mode="json"),
    }
    return hashlib.sha256(json.dumps(values, sort_keys=True).encode()).hexdigest()


def replay(db, request_key, expected):
    existing = db.scalar(select(StockMovement).where(StockMovement.request_key == str(request_key)))
    if existing and not secrets.compare_digest(existing.request_fingerprint, expected):
        raise HTTPException(409, "This operation identifier was already used for another request.")
    return existing


def validate_supplier(db, supplier_id, previous_id=None):
    if supplier_id is None:
        return
    supplier = db.get(Supplier, supplier_id)
    if supplier is None or not supplier.is_active and supplier_id != previous_id:
        raise HTTPException(422, "Choose an active supplier.")


def move(
    db,
    part,
    user,
    kind,
    delta_on_hand,
    delta_reserved,
    reason,
    request_key,
    digest,
    repair=None,
    allocation=None,
    supplier_id=None,
    purchase_price=None,
):
    from backend.services.repairs import audit, record_change

    on_hand, reserved = part.on_hand + delta_on_hand, part.reserved + delta_reserved
    if not 0 <= reserved <= on_hand <= 1000000000:
        raise HTTPException(409, "Insufficient unreserved stock for this operation.")
    part.on_hand, part.reserved = on_hand, reserved
    part.version += 1
    part.updated_at = int(time.time())
    row = StockMovement(
        part_id=part.id,
        repair_id=repair.id if repair else None,
        repair_part_id=allocation.id if allocation else None,
        supplier_id=supplier_id,
        actor_id=user.id,
        kind=kind,
        quantity=max(abs(delta_on_hand), abs(delta_reserved)),
        delta_on_hand=delta_on_hand,
        delta_reserved=delta_reserved,
        on_hand_after=on_hand,
        reserved_after=reserved,
        sku=part.sku,
        name=part.name,
        purchase_price_cents=purchase_price
        if purchase_price is not None
        else allocation.purchase_price_cents
        if allocation
        else part.purchase_price_cents,
        sale_price_cents=allocation.sale_price_cents if allocation else part.sale_price_cents,
        reason=reason,
        request_key=str(request_key),
        request_fingerprint=digest,
    )
    db.add(row)
    db.flush()
    audit(db, user, "stock." + kind, "part", part.id)
    if repair:
        record_change(
            db,
            repair,
            user,
            "repair.part_" + kind,
            {
                "sku": allocation.sku,
                "name": allocation.name,
                "quantity": allocation.quantity,
                "unit_price_cents": allocation.sale_price_cents,
                "reason": reason,
            },
        )
    return row


def create_part(db, data, user):
    digest = fingerprint(user, "part.create", None, data)
    old = replay(db, data.request_key, digest)
    if old:
        return get_part(db, old.part_id)
    if db.scalar(select(Part.id).where(Part.sku == data.sku)):
        raise HTTPException(409, "This SKU already exists, including archived parts.")
    validate_supplier(db, data.supplier_id)
    part = Part(
        **data.model_dump(exclude={"request_key", "opening_quantity"}),
        on_hand=0,
        reserved=0,
        version=1,
    )
    db.add(part)
    db.flush()
    move(
        db,
        part,
        user,
        "opening",
        data.opening_quantity,
        0,
        "Opening stock",
        data.request_key,
        digest,
        supplier_id=data.supplier_id,
    )
    db.commit()
    return part


def edit_part(db, part, data, user):
    from backend.services.repairs import audit

    check_version(part, data.version)
    if db.scalar(select(Part.id).where(Part.sku == data.sku, Part.id != part.id)):
        raise HTTPException(409, "This SKU already exists, including archived parts.")
    validate_supplier(db, data.supplier_id, part.supplier_id)
    changed = False
    for field, value in data.model_dump(exclude={"version"}).items():
        if getattr(part, field) != value:
            setattr(part, field, value)
            changed = True
    if changed:
        part.version += 1
        part.updated_at = int(time.time())
        audit(db, user, "part.updated", "part", part.id)
        db.commit()
        db.expire(part, ["supplier"])
    return part


def manual_stock(db, part, data, user):
    digest = fingerprint(user, "stock.manual", part.id, data)
    if replay(db, data.request_key, digest):
        return part
    check_version(part, data.version)
    if data.kind == "receipt" and not part.is_active:
        raise HTTPException(409, "Restore this part before receiving a delivery.")
    supplier_id = None
    if data.kind == "receipt":
        supplier_id = (
            data.supplier_id if "supplier_id" in data.model_fields_set else part.supplier_id
        )
        validate_supplier(db, supplier_id)
    delta = -data.quantity if data.kind == "write_off" else data.quantity
    move(
        db,
        part,
        user,
        data.kind,
        delta,
        0,
        data.reason,
        data.request_key,
        digest,
        supplier_id=supplier_id,
        purchase_price=data.purchase_price_cents,
    )
    db.commit()
    return part


def ensure_open(repair):
    if repair.status in {"completed", "cancelled"}:
        raise HTTPException(409, "Parts on finalized repairs cannot be changed.")


def reserve_part(db, repair, data, user):
    from backend.services.finance import assert_quote_open
    from backend.services.repairs import ensure_version, touch

    digest = fingerprint(user, "repair.reserve", repair.id, data)
    if replay(db, data.request_key, digest):
        return repair
    ensure_version(repair, data.version)
    ensure_open(repair)
    assert_quote_open(db, repair.id)
    part = get_part(db, data.part_id)
    check_version(part, data.part_version)
    if not part.is_active:
        raise HTTPException(409, "Archived parts cannot be reserved.")
    allocation = RepairPart(
        repair=repair,
        part=part,
        sku=part.sku,
        name=part.name,
        quantity=data.quantity,
        state="reserved",
        purchase_price_cents=part.purchase_price_cents,
        sale_price_cents=part.sale_price_cents,
    )
    db.add(allocation)
    db.flush()
    move(
        db,
        part,
        user,
        "reserve",
        0,
        data.quantity,
        "Reserved for repair",
        data.request_key,
        digest,
        repair=repair,
        allocation=allocation,
    )
    touch(repair)
    db.commit()
    db.expire(repair, ["parts", "changes"])
    return repair


def change_allocation(db, repair, allocation, action, reason, user, request_key, digest):
    states = {
        "use": ("reserved", "used", -allocation.quantity, -allocation.quantity),
        "release": ("reserved", "released", 0, -allocation.quantity),
        "return": ("used", "returned", allocation.quantity, 0),
    }
    before, after, physical, reserved = states[action]
    if allocation.state != before:
        raise HTTPException(409, "This reservation has already been resolved or used.")
    part = get_part(db, allocation.part_id)
    move(
        db,
        part,
        user,
        action,
        physical,
        reserved,
        reason,
        request_key,
        digest,
        repair=repair,
        allocation=allocation,
    )
    allocation.state = after
    allocation.updated_at = int(time.time())


def repair_part_action(db, repair, allocation_id, data, user):
    from backend.services.finance import assert_quote_open
    from backend.services.repairs import ensure_version, touch

    allocation = next((row for row in repair.parts if row.id == allocation_id), None)
    if allocation is None:
        raise HTTPException(404, "Repair part not found.")
    digest = fingerprint(user, "repair.part." + data.action, allocation.id, data)
    if replay(db, data.request_key, digest):
        return repair
    ensure_version(repair, data.version)
    ensure_open(repair)
    if data.action == "return":
        assert_quote_open(db, repair.id)
    change_allocation(
        db, repair, allocation, data.action, data.reason, user, data.request_key, digest
    )
    touch(repair)
    db.commit()
    db.expire(repair, ["parts", "changes"])
    return repair


def release_for_cancellation(db, repair, user):
    for allocation in repair.parts:
        if allocation.state == "reserved":
            key = str(uuid4())
            change_allocation(
                db,
                repair,
                allocation,
                "release",
                "Repair cancelled",
                user,
                key,
                hashlib.sha256(key.encode()).hexdigest(),
            )
