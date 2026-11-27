"""Migration drift, downgrade and upgrade from an initial empty database."""

from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, inspect, text

from backend.core.config import PROJECT_ROOT


def test_migration_matches_metadata_and_downgrades(app):
    config = Config(str(PROJECT_ROOT / "alembic.ini"))
    command.check(config)
    command.downgrade(config, "base")
    engine = create_engine(app.state.settings.database_url)
    try:
        assert set(inspect(engine).get_table_names()) <= {"alembic_version"}
    finally:
        engine.dispose()
    command.upgrade(config, "head")
    command.check(config)


def test_upgrade_from_v010_empty_database_with_spaces_and_percent(tmp_path, monkeypatch):
    path = tmp_path / "SQLite space %" / "old.db"
    path.parent.mkdir()
    url = f"sqlite:///{path.as_posix()}"
    engine = create_engine(url)
    with engine.begin() as connection:
        connection.execute(
            text("CREATE TABLE alembic_version (version_num VARCHAR(32) NOT NULL PRIMARY KEY)")
        )
    engine.dispose()
    monkeypatch.setenv("SERVICEHUB_DATABASE_URL", url)
    monkeypatch.chdir(tmp_path)
    config = Config(str(PROJECT_ROOT / "alembic.ini"))
    command.upgrade(config, "head")
    command.check(config)
    engine = create_engine(url)
    try:
        with engine.connect() as connection:
            assert connection.scalar(text("SELECT count(*) FROM users")) == 0
            assert connection.scalar(text("SELECT is_demo FROM settings WHERE id=1")) == 0
    finally:
        engine.dispose()
