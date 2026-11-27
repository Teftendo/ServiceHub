"""Use the same settings and SQLAlchemy metadata as the application."""

from logging.config import fileConfig

from alembic import context

from backend import models  # noqa: F401 -- register domain models when they are added
from backend.core.config import Settings
from backend.database import Base, Database

config = context.config
if config.config_file_name:
    fileConfig(config.config_file_name)
target_metadata = Base.metadata


def run_migrations_offline() -> None:
    context.configure(
        url=Settings().database_url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        render_as_batch=True,
        compare_type=True,
    )
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    # Reuse directory creation and SQLite connection settings from the backend.
    database = Database(Settings().database_url)
    try:
        with database.engine.connect() as connection:
            # SQLite batch rebuilds must not fire CASCADE/SET NULL on child rows.
            # Use the DBAPI connection before SQLAlchemy begins its transaction.
            raw = connection.connection.driver_connection
            raw.execute("PRAGMA foreign_keys=OFF")
            context.configure(
                connection=connection,
                target_metadata=target_metadata,
                render_as_batch=True,
                compare_type=True,
            )
            try:
                with context.begin_transaction():
                    context.run_migrations()
                    if connection.exec_driver_sql("PRAGMA foreign_key_check").first():
                        raise RuntimeError("Migration left invalid foreign key references.")
            finally:
                raw.execute("PRAGMA foreign_keys=ON")
    finally:
        database.dispose()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
