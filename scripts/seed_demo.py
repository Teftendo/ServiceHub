"""Opt-in fictional portfolio dataset. Does not reset or overwrite existing data."""

import secrets
import time

from sqlalchemy import func, select

from backend.core.config import Settings
from backend.core.security import hash_password
from backend.database import Database
from backend.models import (
    Customer,
    Repair,
    RepairChange,
    RepairComment,
    RepairHistory,
    RepairItem,
    Service,
    User,
    WorkshopSettings,
)
from backend.services.repairs import audit

SERVICES = [
    (
        "Display replacement",
        "smartphone",
        "Replacement display, fitting and touch calibration. Final price depends on the model.",
        8900,
        90,
    ),
    (
        "Battery replacement",
        "smartphone",
        "Battery replacement with charging and battery health checks.",
        4900,
        45,
    ),
    (
        "Computer diagnostics",
        "computer",
        "Hardware and software diagnostics with a written repair estimate.",
        3500,
        60,
    ),
    (
        "Desktop maintenance",
        "computer",
        "Internal cleaning, thermal paste replacement and a stability check.",
        5900,
        90,
    ),
    (
        "Laptop screen repair",
        "laptop",
        "Display assembly inspection and replacement for a compatible panel.",
        11900,
        120,
    ),
    (
        "Laptop cooling service",
        "laptop",
        "Fan cleaning, thermal servicing and temperature testing.",
        6900,
        90,
    ),
    (
        "Console HDMI repair",
        "console",
        "HDMI port replacement and video output testing.",
        9900,
        150,
    ),
    (
        "Controller repair",
        "console",
        "Stick drift diagnostics, module replacement and calibration.",
        3900,
        60,
    ),
    (
        "Electronics diagnostics",
        "electronics",
        "Board-level fault assessment and a repair feasibility estimate.",
        4500,
        90,
    ),
    (
        "Charging port repair",
        "electronics",
        "Connector inspection, replacement and power delivery testing.",
        6500,
        90,
    ),
]

PATHS = {
    "received": ["received"],
    "diagnosing": ["received", "diagnosing"],
    "awaiting_approval": ["received", "diagnosing", "awaiting_approval"],
    "awaiting_parts": ["received", "diagnosing", "awaiting_parts"],
    "in_progress": ["received", "diagnosing", "in_progress"],
    "testing": ["received", "diagnosing", "in_progress", "testing"],
    "ready": ["received", "diagnosing", "in_progress", "testing", "ready"],
    "completed": ["received", "diagnosing", "in_progress", "testing", "ready", "completed"],
    "cancelled": ["received", "diagnosing", "cancelled"],
}


def seed(db, password: str) -> bool:
    """Seed atomically; return False for an already seeded demonstration database."""
    settings = db.get(WorkshopSettings, 1)
    populated = any(
        db.scalar(select(func.count()).select_from(model))
        for model in (User, Service, Customer, Repair)
    )
    if populated:
        if settings.is_demo:
            return False
        raise ValueError("Demonstration data can only be added to a clean database.")
    if not 12 <= len(password) <= 128:
        raise ValueError("Use a password between 12 and 128 characters.")
    settings.name = "Teftendo ServiceHub"
    settings.tagline = "Phone and computer repairs"
    settings.email = "hello@example.com"
    settings.phone = "+1 202-555-0147"
    settings.address = "18 Example Lane, Demo City"
    settings.opening_hours = "Mon–Fri 09:00–18:00 · Sat 10:00–14:00"
    settings.currency = "EUR"
    settings.is_demo = True
    users = [
        User(name=name, email=email, role=role, password_hash=hash_password(password))
        for name, email, role in [
            ("Alex Morgan", "admin@example.com", "admin"),
            ("Jamie Chen", "jamie@example.com", "technician"),
            ("Sam Taylor", "sam@example.com", "technician"),
        ]
    ]
    services = [
        Service(
            name=name,
            category=category,
            description=description,
            price_cents=price,
            duration_minutes=minutes,
        )
        for name, category, description, price, minutes in SERVICES
    ]
    names = [
        "Olivia Parker",
        "Noah Bennett",
        "Emma Wilson",
        "Liam Carter",
        "Mia Foster",
        "Ethan Brooks",
        "Sofia Reed",
        "Lucas Hayes",
        "Ava Collins",
        "Theo Martin",
    ]
    customers = [
        Customer(
            name=name,
            email=name.lower().replace(" ", ".") + "@example.com",
            phone=f"+1 202-555-{120 + index:04d}",
        )
        for index, name in enumerate(names)
    ]
    db.add_all(users + services + customers)
    db.flush()
    examples = [
        (0, "iPhone 13", "Display cracked after a drop; touch input is intermittent.", "received"),
        (
            5,
            "Lenovo ThinkPad T14",
            "Fan is loud and the laptop gets hot during video calls.",
            "diagnosing",
        ),
        (6, "PlayStation 5", "No HDMI output after the console was moved.", "awaiting_parts"),
        (
            2,
            "Custom desktop PC",
            "Computer restarts unexpectedly while playing games.",
            "in_progress",
        ),
        (1, "Samsung Galaxy S22", "Battery drains quickly and the back cover is lifting.", "ready"),
        (
            4,
            "Dell XPS 13",
            "The display has vertical lines and occasional flickering.",
            "awaiting_approval",
        ),
        (
            7,
            "Xbox Series controller",
            "Left analogue stick drifts when it is not being touched.",
            "testing",
        ),
        (
            9,
            "USB-C audio interface",
            "The charging connector is loose and disconnects.",
            "diagnosing",
        ),
        (3, "HP Pavilion desktop", "Dust buildup and high temperatures under load.", "completed"),
        (0, "Google Pixel 7", "Broken screen; the phone still powers on.", "completed"),
        (
            8,
            "Bluetooth speaker",
            "The speaker no longer turns on or accepts a charge.",
            "cancelled",
        ),
        (5, "ASUS Zenbook 14", "Thermal throttling and excessive fan noise.", "completed"),
        (6, "Xbox Series X", "The HDMI connector is damaged and video cuts out.", "completed"),
        (1, "iPhone 12 mini", "Battery health is low and the phone shuts down early.", "completed"),
        (
            8,
            "Studio monitor",
            "Intermittent audio and a crackling sound from the input.",
            "in_progress",
        ),
        (7, "DualSense controller", "Right trigger does not register reliably.", "completed"),
    ]
    current = int(time.time())
    for index, (service_index, device, issue, status) in enumerate(examples):
        service = services[service_index]
        created = current - (index + 2) * 86400
        path = PATHS[status]
        repair = Repair(
            reference=f"SH-DEMO{index + 1:04d}",
            customer=customers[index % len(customers)],
            service=service,
            assignee=users[1 + index % 2] if index else None,
            device=device,
            category=service.category,
            issue=issue,
            status=status,
            tracking_token=secrets.token_urlsafe(32),
            currency="EUR",
            created_at=created,
            updated_at=created + (len(path) - 1) * 3600,
            internal_notes="Fictional portfolio order. No real customer data.",
        )
        repair.items.append(
            RepairItem(description=service.name, quantity=1, unit_price_cents=service.price_cents)
        )
        for step, state in enumerate(path):
            repair.history.append(
                RepairHistory(
                    from_status=path[step - 1] if step else None,
                    to_status=state,
                    actor_id=users[1 + index % 2].id if step else None,
                    created_at=created + step * 3600,
                )
            )
            repair.changes.append(
                RepairChange(
                    kind="repair.created" if step == 0 else "repair.status_changed",
                    actor_id=users[1 + index % 2].id if step else None,
                    details={
                        "status": {"before": path[step - 1] if step else None, "after": state}
                    },
                    created_at=created + step * 3600,
                )
            )
        if status in {"awaiting_parts", "testing", "ready", "completed"}:
            updates = {
                "awaiting_parts": (
                    "The replacement part has been ordered. We will update you when it arrives."
                ),
                "testing": "Repair work is finished. We are checking the device before collection.",
                "ready": "Your device has passed testing and is ready for collection.",
                "completed": (
                    "Your repair is complete. Thank you for giving your device another chapter."
                ),
            }
            repair.comments.append(
                RepairComment(
                    author_id=users[1 + index % 2].id,
                    visibility="public",
                    body=updates[status],
                    created_at=repair.updated_at,
                )
            )
            repair.comments.append(
                RepairComment(
                    author_id=users[1 + index % 2].id,
                    visibility="internal",
                    body="Demo technician note: verify the saved test results before closing.",
                    created_at=repair.updated_at,
                )
            )
        db.add(repair)
    audit(db, users[0], "demo.seeded", "settings", 1)
    db.flush()
    from scripts.seed_inventory import seed as seed_inventory

    seed_inventory(db, include_repairs=True, commit=False)
    from scripts.seed_finance import seed as seed_finance

    seed_finance(db, commit=False)
    db.commit()
    return True


def run():
    from backend.cli import read_password

    database = Database(Settings().database_url)
    try:
        with database.session_factory() as db:
            db.connection(execution_options={"sqlite_begin_mode": "IMMEDIATE"})
            settings = db.get(WorkshopSettings, 1)
            if settings.is_demo:
                print("Demo data is already present; nothing was changed.")
                return
            password = read_password("Choose a local demo password for the three demo accounts: ")
            if seed(db, password):
                print("Fictional demo data added. Sign in with the password you just chose:")
                print("admin@example.com (administrator)")
                print("jamie@example.com / sam@example.com (technicians)")
    finally:
        database.dispose()


if __name__ == "__main__":
    from backend.cli import migrate

    migrate()
    run()
