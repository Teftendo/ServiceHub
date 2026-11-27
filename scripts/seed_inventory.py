"""Opt-in fictional inventory. Existing inventory and business installations are never reset."""

import hashlib
import time
from uuid import uuid4

from sqlalchemy import func, select

from backend.models import Part, Repair, RepairPart, StockMovement, Supplier, User, WorkshopSettings
from backend.services.inventory import change_allocation, move
from backend.services.repairs import touch

EXAMPLES = [
    ("IPH13-OLED", "iPhone 13 OLED display", "smartphone", ["iPhone 13"], 5400, 8900, 8, 3, 0),
    (
        "IPH13-BAT",
        "iPhone 13 battery",
        "smartphone",
        ["iPhone 13", "iPhone 13 Pro"],
        1450,
        2900,
        16,
        5,
        0,
    ),
    ("S22-BAT", "Galaxy S22 battery", "smartphone", ["Samsung Galaxy S22"], 1800, 3400, 2, 4, 0),
    (
        "USB-C-24",
        "USB-C replacement connector",
        "electronics",
        ["USB-C audio interfaces"],
        350,
        1200,
        22,
        8,
        2,
    ),
    (
        "LCD-14-FHD",
        "14-inch FHD laptop panel",
        "laptop",
        ["ThinkPad T14", "Latitude 5420"],
        4800,
        7900,
        5,
        2,
        1,
    ),
    ("RAM-DDR4-16", "16 GB DDR4 memory", "computer", ["DDR4 desktop systems"], 2700, 4500, 7, 3, 1),
    (
        "SSD-NVME-1T",
        "1 TB NVMe SSD",
        "computer",
        ["PCIe NVMe M.2 2280 systems"],
        5200,
        7900,
        9,
        3,
        1,
    ),
    (
        "FAN-T14-G1",
        "ThinkPad T14 cooling fan",
        "laptop",
        ["ThinkPad T14 Gen 1"],
        1900,
        3500,
        0,
        2,
        1,
    ),
    ("PS5-HDMI", "PlayStation 5 HDMI port", "console", ["PlayStation 5"], 650, 1900, 6, 3, 2),
    ("XSX-HDMI", "Xbox Series X HDMI port", "console", ["Xbox Series X"], 600, 1800, 2, 3, 2),
    (
        "STICK-ALPS",
        "Analogue stick module",
        "console",
        ["Xbox Series controller", "DualSense"],
        280,
        900,
        24,
        8,
        2,
    ),
    ("TRIGGER-DS", "DualSense trigger assembly", "console", ["DualSense"], 450, 1400, 5, 2, 2),
    (
        "CAP-1000-25",
        "1000 µF 25 V capacitor",
        "electronics",
        ["Audio amplifiers", "Power boards"],
        65,
        250,
        35,
        10,
        2,
    ),
    ("PASTE-4G", "Thermal compound 4 g", "computer", ["CPU and GPU heatsinks"], 420, 950, 12, 4, 1),
    ("LEGACY-6S-LCD", "iPhone 6s LCD assembly", "smartphone", ["iPhone 6s"], 1700, 3200, 2, 0, 0),
]


def seed(db, include_repairs=False, commit=True):
    settings = db.get(WorkshopSettings, 1)
    if not settings.is_demo:
        raise ValueError(
            "Inventory demo data is allowed only in an explicitly seeded demo database."
        )
    if any(
        db.scalar(select(func.count()).select_from(model))
        for model in (Part, Supplier, StockMovement, RepairPart)
    ):
        return False
    actor = db.scalar(select(User).where(User.role == "admin").order_by(User.id))
    if actor is None:
        raise ValueError("Seed the demonstration employees first.")
    suppliers = [
        Supplier(
            name="Northline Mobile Components",
            contact_name="Avery Clarke",
            email="orders@northline.example.com",
            phone="+1 202-555-0142",
            address="18 Example Lane, Demo City",
        ),
        Supplier(
            name="Vertex Computing Supply",
            contact_name="Morgan Ellis",
            email="sales@vertex.example.com",
            phone="+1 202-555-0163",
            address="42 Sample Road, Demo City",
        ),
        Supplier(
            name="Circuit & Console Parts",
            contact_name="Taylor Brooks",
            email="parts@circuit.example.com",
            phone="+1 202-555-0175",
            address="7 Fictional Avenue, Demo City",
        ),
    ]
    db.add_all(suppliers)
    db.flush()
    parts = []

    def event(
        part,
        kind,
        physical,
        reserved=0,
        reason="Fictional demo delivery",
        repair=None,
        allocation=None,
    ):
        key = str(uuid4())
        row = move(
            db,
            part,
            actor,
            kind,
            physical,
            reserved,
            reason,
            key,
            hashlib.sha256(key.encode()).hexdigest(),
            repair=repair,
            allocation=allocation,
            supplier_id=part.supplier_id if kind in {"receipt", "opening"} else None,
        )
        row.created_at = int(time.time()) - (18 - len(parts)) * 86400
        return row

    for sku, name, category, models, purchase, sale, quantity, minimum, supplier in EXAMPLES:
        part = Part(
            sku=sku,
            name=name,
            description=(
                "Fictional compatible replacement; verify model and revision before installation."
            ),
            category=category,
            compatible_models=models,
            purchase_price_cents=purchase,
            sale_price_cents=sale,
            supplier_id=suppliers[supplier].id,
            on_hand=0,
            reserved=0,
            minimum_stock=minimum,
            version=1,
            is_active=not sku.startswith("LEGACY"),
        )
        db.add(part)
        db.flush()
        event(part, "receipt" if quantity else "opening", quantity)
        parts.append(part)
    event(parts[12], "write_off", -2, reason="Damaged leads found during incoming inspection")
    event(parts[13], "adjustment", -1, reason="Cycle count: one opened tube removed")
    event(parts[12], "return", 1, reason="Unused component returned from the workbench")
    if include_repairs:
        for reference, part in (("SH-DEMO0003", parts[8]), ("SH-DEMO0007", parts[10])):
            repair = db.scalar(select(Repair).where(Repair.reference == reference))
            if repair is None:
                continue
            allocation = RepairPart(
                repair=repair,
                part=part,
                sku=part.sku,
                name=part.name,
                quantity=1,
                state="reserved",
                purchase_price_cents=part.purchase_price_cents,
                sale_price_cents=part.sale_price_cents,
            )
            db.add(allocation)
            db.flush()
            event(
                part, "reserve", 0, 1, "Reserved for the demonstration repair", repair, allocation
            )
            # Split only fresh seed estimates into labor and stock; never edit an upgraded order.
            repair.items[0].description = (
                "HDMI port fitting and testing"
                if part == parts[8]
                else "Controller calibration and labor"
            )
            repair.items[0].unit_price_cents -= part.sale_price_cents
            if reference == "SH-DEMO0007":
                key = str(uuid4())
                change_allocation(
                    db,
                    repair,
                    allocation,
                    "use",
                    "Module installed and calibrated",
                    actor,
                    key,
                    hashlib.sha256(key.encode()).hexdigest(),
                )
            touch(repair)
    if commit:
        db.commit()
    return True


def run():
    from backend.core.config import Settings
    from backend.database import Database

    database = Database(Settings().database_url)
    try:
        with database.session_factory() as db:
            db.connection(execution_options={"sqlite_begin_mode": "IMMEDIATE"})
            print(
                "Fictional inventory added."
                if seed(db)
                else "Inventory exists; nothing was changed."
            )
    finally:
        database.dispose()


if __name__ == "__main__":
    from backend.cli import migrate

    migrate()
    run()
