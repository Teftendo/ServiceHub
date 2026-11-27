"""The inventory migration preserves every original field, comment and capability."""

import secrets
import sqlite3
import time
from contextlib import closing

from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient

from backend.core.config import PROJECT_ROOT, Settings
from backend.core.security import SESSION_COOKIE, hash_password, token_digest
from backend.main import create_app


def test_v03_upgrade_preserves_all_original_rows_and_capabilities(tmp_path, monkeypatch):
    path = tmp_path / "populated v03.db"
    monkeypatch.setenv("SERVICEHUB_DATABASE_URL", f"sqlite:///{path.as_posix()}")
    config = Config(str(PROJECT_ROOT / "alembic.ini"))
    command.upgrade(config, "0002_operations")
    now = int(time.time())
    cookie, tracking = secrets.token_urlsafe(32), secrets.token_urlsafe(32)
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("PRAGMA foreign_keys=ON")
        db.execute(
            "INSERT INTO users VALUES (1,?,?,?,?,?,?)",
            (
                "saved@example.com",
                "Saved Admin",
                hash_password("Saved test password!"),
                "admin",
                True,
                now,
            ),
        )
        db.execute(
            "INSERT INTO customers (id,name,email,phone,created_at,updated_at,version) "
            "VALUES (1,'Saved Customer','customer@example.com','555',?,?,4)",
            (now, now + 1),
        )
        db.execute(
            "INSERT INTO repairs (id,reference,customer_id,service_id,assigned_to_id,device,"
            "category,issue,internal_notes,status,currency,tracking_token,request_key,"
            "request_fingerprint,version,created_at,updated_at) "
            "VALUES (1,'SH-SAVED',1,NULL,1,'Saved phone','smartphone','Saved private issue',"
            "'Saved internal note','diagnosing','EUR',?,NULL,NULL,5,?,?)",
            (tracking, now, now + 1),
        )
        db.execute("INSERT INTO repair_items VALUES (1,1,'Existing service',2,505)")
        db.execute("INSERT INTO repair_history VALUES (1,1,1,'received','diagnosing',?)", (now,))
        db.execute(
            "INSERT INTO repair_comments VALUES (1,1,1,'public','Saved public update',?)", (now,)
        )
        db.execute(
            "INSERT INTO repair_comments VALUES (2,1,1,'internal','Saved secret comment',?)", (now,)
        )
        db.execute(
            "INSERT INTO repair_changes VALUES (1,1,1,'repair.updated',?,?)",
            ('{"internal_notes":{"before":"","after":"Saved internal note"}}', now),
        )
        db.execute(
            "INSERT INTO sessions VALUES (?,1,'saved-csrf',?,?)",
            (token_digest(cookie), now, now + 3600),
        )
        db.execute("INSERT INTO audit_logs VALUES (1,1,'repair.updated','repair',1,?)", (now,))
        db.execute("UPDATE settings SET name='Preserved workshop'")
        tables = [
            row[0]
            for row in db.execute(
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
        assert db.execute("SELECT COUNT(*) FROM parts").fetchone()[0] == 0
        assert db.execute("SELECT COUNT(*) FROM stock_movements").fetchone()[0] == 0
    with TestClient(create_app(Settings(_env_file=None, allowed_hosts=["testserver"]))) as client:
        client.cookies.set(SESSION_COOKIE, cookie)
        assert client.get("/api/v1/auth/me").json()["user"]["email"] == "saved@example.com"
        repair = client.get("/api/v1/repairs/1").json()
        assert repair["total_cents"] == repair["labor_total_cents"] == 1010
        assert repair["parts"] == [] and len(repair["comments"]) == 2
        public = client.get("/api/v1/public/track", headers={"X-Tracking-Token": tracking})
        assert public.status_code == 200 and public.json()["total_cents"] == 1010
        assert "Saved public update" in public.text and "Saved secret comment" not in public.text
