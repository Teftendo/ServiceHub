"""The operations migration preserves every existing field and token."""

import secrets
import sqlite3
import time

from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient

from backend.core.config import PROJECT_ROOT, Settings
from backend.core.security import SESSION_COOKIE, hash_password, token_digest
from backend.main import create_app


def test_populated_v02_upgrade_preserves_rows_login_tracking_and_audit(tmp_path, monkeypatch):
    path = tmp_path / "upgrade.db"
    monkeypatch.setenv("SERVICEHUB_DATABASE_URL", f"sqlite:///{path.as_posix()}")
    config = Config(str(PROJECT_ROOT / "alembic.ini"))
    command.upgrade(config, "0001_initial")
    now = int(time.time())
    cookie = secrets.token_urlsafe(32)
    tracking = secrets.token_urlsafe(32)
    connection = sqlite3.connect(path)
    try:
        connection.execute("PRAGMA foreign_keys=ON")
        connection.execute(
            "INSERT INTO users VALUES (1,?,?,?,?,?,?)",
            (
                "legacy@example.com",
                "Legacy Admin",
                hash_password("Fixture legacy password!"),
                "admin",
                True,
                now,
            ),
        )
        connection.execute(
            "INSERT INTO customers VALUES (1,?,?,?,?)",
            ("Legacy Customer", "customer@example.com", "+1 202-555-0101", now),
        )
        connection.execute(
            "INSERT INTO services VALUES (1,?,?,?,?,?,?,?)",
            ("Legacy service", "laptop", "Original saved service", 505, 60, True, now),
        )
        connection.execute(
            """INSERT INTO repairs
            (id,reference,customer_id,service_id,assigned_to_id,device,category,issue,internal_notes,
             status,currency,tracking_token,request_key,request_fingerprint,version,created_at,updated_at)
            VALUES (1,'SH-LEGACY',1,1,1,'Legacy laptop','laptop','Original private issue',
                    'Original internal note','diagnosing','EUR',?,NULL,NULL,3,?,?)""",
            (tracking, now, now + 2),
        )
        connection.execute("INSERT INTO repair_items VALUES (1,1,'Saved estimate',2,505)")
        connection.execute("INSERT INTO repair_history VALUES (1,1,NULL,NULL,'received',?)", (now,))
        connection.execute(
            "INSERT INTO repair_history VALUES (2,1,1,'received','diagnosing',?)", (now + 1,)
        )
        connection.execute(
            "INSERT INTO audit_logs VALUES (1,1,'repair.updated','repair',1,?)", (now + 2,)
        )
        connection.execute(
            "INSERT INTO sessions VALUES (?,1,'csrf-fixture',?,?)",
            (token_digest(cookie), now, now + 3600),
        )
        connection.execute("INSERT INTO rate_limits VALUES ('fixture-counter',2,?)", (now + 3600,))
        connection.execute("UPDATE settings SET name='Saved workshop',email='saved@example.com'")
        connection.commit()
        tables = [
            row[0]
            for row in connection.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name!='alembic_version'"
            )
        ]
        snapshot = {}
        for table in tables:
            columns = [row[1] for row in connection.execute(f'PRAGMA table_info("{table}")')]
            selection = ",".join(f'"{column}"' for column in columns)
            snapshot[table] = (
                selection,
                connection.execute(f'SELECT {selection} FROM "{table}" ORDER BY 1').fetchall(),
            )
    finally:
        connection.close()
    command.upgrade(config, "head")
    command.check(config)
    connection = sqlite3.connect(path)
    try:
        for table, (selection, rows) in snapshot.items():
            assert (
                connection.execute(f'SELECT {selection} FROM "{table}" ORDER BY 1').fetchall()
                == rows
            )
        assert connection.execute("SELECT version,updated_at FROM customers").fetchone() == (1, now)
        assert connection.execute("PRAGMA foreign_key_check").fetchall() == []
        assert connection.execute("SELECT count(*) FROM repair_changes").fetchone()[0] == 3
    finally:
        connection.close()
    command.upgrade(config, "head")
    app = create_app(Settings(_env_file=None, allowed_hosts=["testserver"]))
    with TestClient(app) as client:
        client.cookies.set(SESSION_COOKIE, cookie)
        assert client.get("/api/v1/auth/me").json()["user"]["email"] == "legacy@example.com"
        assert client.get("/api/v1/repairs/1").json()["internal_notes"] == "Original internal note"
        result = client.get("/api/v1/public/track", headers={"X-Tracking-Token": tracking})
        assert result.status_code == 200 and result.json()["total_cents"] == 1010
        assert "Original internal note" not in result.text
