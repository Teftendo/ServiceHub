"""Authorized aggregates and zero-filled daily activity, using UTC day boundaries."""

from datetime import UTC, datetime, time, timedelta

from sqlalchemy import func, select

from backend.models import Repair, RepairHistory, RepairItem, RepairPart, WorkshopSettings
from backend.repositories.repairs import visible_repairs
from backend.services.repairs import repair_summary


def dashboard_data(db, user, days=30):
    authorized = visible_repairs(user).with_only_columns(Repair.id).subquery()
    scope = Repair.id.in_(select(authorized.c.id))
    groups = dict(
        db.execute(select(Repair.status, func.count()).where(scope).group_by(Repair.status)).all()
    )
    total_value = db.scalar(
        select(func.coalesce(func.sum(RepairItem.quantity * RepairItem.unit_price_cents), 0))
        .join(Repair)
        .where(scope, Repair.status == "completed")
    )
    total_value += db.scalar(
        select(func.coalesce(func.sum(RepairPart.quantity * RepairPart.sale_price_cents), 0))
        .join(Repair)
        .where(scope, Repair.status == "completed", RepairPart.state == "used")
    )
    today = datetime.now(UTC).date()
    first_day = today - timedelta(days=days - 1)
    start = int(datetime.combine(first_day, time.min, UTC).timestamp())
    end = int(datetime.combine(today + timedelta(days=1), time.min, UTC).timestamp())
    created_day = func.date(Repair.created_at, "unixepoch")
    created = dict(
        db.execute(
            select(created_day, func.count())
            .where(scope, Repair.created_at >= start, Repair.created_at < end)
            .group_by(created_day)
        ).all()
    )
    completed_day = func.date(RepairHistory.created_at, "unixepoch")
    completed = dict(
        db.execute(
            select(completed_day, func.count())
            .join(Repair)
            .where(
                scope,
                RepairHistory.to_status == "completed",
                RepairHistory.created_at >= start,
                RepairHistory.created_at < end,
            )
            .group_by(completed_day)
        ).all()
    )
    activity = []
    for offset in range(days):
        day = (first_day + timedelta(days=offset)).isoformat()
        activity.append(
            {"date": day, "created": created.get(day, 0), "completed": completed.get(day, 0)}
        )
    recent = db.scalars(
        visible_repairs(user).order_by(Repair.created_at.desc(), Repair.id.desc()).limit(5)
    )
    return {
        "total_repairs": sum(groups.values()),
        "new_repairs": groups.get("received", 0),
        "active_repairs": sum(
            count for state, count in groups.items() if state not in {"completed", "cancelled"}
        ),
        "completed_repairs": groups.get("completed", 0),
        "ready_repairs": groups.get("ready", 0),
        "completed_total_cents": total_value,
        "currency": db.get(WorkshopSettings, 1).currency,
        "statuses": groups,
        "recent": [repair_summary(row) for row in recent],
        "activity": activity,
        "activity_days": days,
        "timezone": "UTC",
    }
