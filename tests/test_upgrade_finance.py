"""Populated stock and repair records survive the additive finance migration."""

import secrets
import sqlite3
import time
from contextlib import closing
from uuid import uuid4

from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient

from backend.core.config import PROJECT_ROOT, Settings
from backend.core.security import SESSION_COOKIE, hash_password, token_digest
from backend.main import create_app


def test_v04_upgrade_preserves_inventory_orders_and_session(tmp_path, monkeypatch):
    path = tmp_path / "populated-v04.db"
    monkeypatch.setenv("SERVICEHUB_DATABASE_URL", f"sqlite:///{path.as_posix()}")
    config = Config(str(PROJECT_ROOT / "alembic.ini"))
    command.upgrade(config, "0003_inventory")
    now = int(time.time())
    cookie, tracking = secrets.token_urlsafe(32), secrets.token_urlsafe(32)
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("PRAGMA foreign_keys=ON")
        db.execute(
            "INSERT INTO users (id,email,name,password_hash,role,is_active,created_at) "
            "VALUES (1,?,?,?,?,?,?)",
            (
                "owner@example.com",
                "Saved Owner",
                hash_password("Saved test password!"),
                "admin",
                1,
                now,
            ),
        )
        db.execute(
            "INSERT INTO customers (id,name,email,phone,created_at,updated_at,version) "
            "VALUES (1,'Saved Customer','customer@example.com','555',?,?,1)",
            (now, now),
        )
        db.execute(
            "INSERT INTO repairs (id,reference,customer_id,device,category,issue,internal_notes,"
            "status,currency,tracking_token,version,created_at,updated_at) "
            "VALUES (1,'SH-SAVED',1,'Saved device','electronics','Saved issue','Private',"
            "'in_progress','EUR',?,1,?,?)",
            (tracking, now, now),
        )
        db.execute(
            "INSERT INTO repair_items (repair_id,description,quantity,unit_price_cents) "
            "VALUES (1,'Existing work',1,1000)"
        )
        db.execute(
            "INSERT INTO suppliers (id,name,contact_name,email,phone,address,notes,is_active,"
            "version,created_at,updated_at) VALUES (1,'Saved Supplier','','','','','',1,1,?,?)",
            (now, now),
        )
        db.execute(
            "INSERT INTO parts (id,sku,name,description,category,compatible_models,supplier_id,"
            "purchase_price_cents,sale_price_cents,on_hand,reserved,minimum_stock,is_active,"
            "version,created_at,updated_at) VALUES (1,'SAVED-01','Saved Part','','electronics',"
            "'[\"Saved device\"]',1,300,600,4,0,2,1,1,?,?)",
            (now, now),
        )
        db.execute(
            "INSERT INTO repair_parts (id,repair_id,part_id,sku,name,quantity,state,"
            "purchase_price_cents,sale_price_cents,created_at,updated_at) "
            "VALUES (1,1,1,'SAVED-01','Saved Part',1,'used',300,600,?,?)",
            (now, now),
        )
        for kind, quantity, physical, reserved, on_hand, reserve in (
            ("receipt", 5, 5, 0, 5, 0),
            ("reserve", 1, 0, 1, 5, 1),
            ("use", 1, -1, -1, 4, 0),
        ):
            db.execute(
                "INSERT INTO stock_movements "
                "(part_id,repair_id,repair_part_id,supplier_id,actor_id,"
                "kind,quantity,delta_on_hand,delta_reserved,on_hand_after,reserved_after,sku,name,"
                "purchase_price_cents,sale_price_cents,reason,request_key,request_fingerprint,created_at)"
                " VALUES (1,1,1,1,1,?,?,?,?,?,?,'SAVED-01','Saved Part',300,600,"
                "'Saved action',?,?,?)",
                (kind, quantity, physical, reserved, on_hand, reserve, str(uuid4()), "saved", now),
            )
        db.execute(
            "INSERT INTO sessions (token_hash,user_id,csrf_token,created_at,expires_at) "
            "VALUES (?,1,'saved-csrf',?,?)",
            (token_digest(cookie), now, now + 3600),
        )
        tables = [
            name
            for (name,) in db.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name!='alembic_version'"
            )
        ]
        original = {
            table: db.execute(f'SELECT * FROM "{table}" ORDER BY 1').fetchall() for table in tables
        }
    command.upgrade(config, "head")
    command.check(config)
    command.upgrade(config, "head")
    with closing(sqlite3.connect(path)) as db:
        for table, rows in original.items():
            upgraded = db.execute(f'SELECT * FROM "{table}" ORDER BY 1').fetchall()
            if rows:
                assert [row[: len(rows[0])] for row in upgraded] == rows
            else:
                assert upgraded == rows
        assert db.execute("SELECT labor_cost_cents FROM repairs WHERE id=1").fetchone() == (0,)
        assert db.execute("PRAGMA foreign_key_check").fetchall() == []
        for table in ("invoices", "payments", "expenses", "expense_changes"):
            assert db.execute(f'SELECT COUNT(*) FROM "{table}"').fetchone()[0] == 0
    with TestClient(create_app(Settings(_env_file=None, allowed_hosts=["testserver"]))) as client:
        client.cookies.set(SESSION_COOKIE, cookie)
        assert client.get("/api/v1/auth/me").json()["user"]["email"] == "owner@example.com"
        repair = client.get("/api/v1/repairs/1").json()
        assert repair["total_cents"] == 1600 and repair["parts"][0]["state"] == "used"
        assert client.get("/api/v1/inventory/dashboard").json()["total_units"] == 4
