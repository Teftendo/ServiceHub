"""Load environment settings independently of the current working directory."""

from pathlib import Path

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy.engine import make_url
from sqlalchemy.exc import ArgumentError

PROJECT_ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="SERVICEHUB_",
        env_file=(PROJECT_ROOT / ".env", PROJECT_ROOT / "servicehub.env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    database_url: str = "sqlite:///./data/servicehub.db"
    demo_login_enabled: bool = False
    demo_viewer_email: str = "viewer@example.com"
    cookie_secure: bool = False
    session_hours: int = 12
    allowed_hosts: list[str] = ["localhost", "127.0.0.1", "[::1]"]
    login_limit: int = 10
    request_limit: int = 10

    @field_validator("session_hours", "login_limit", "request_limit")
    @classmethod
    def positive_limit(cls, value: int) -> int:
        if not 1 <= value <= 10000:
            raise ValueError("Use a positive limit no greater than 10000.")
        return value

    @field_validator("database_url")
    @classmethod
    def resolve_database_url(cls, value: str) -> str:
        try:
            url = make_url(value)
        except ArgumentError as error:
            raise ValueError("Provide a valid SQLite database URL.") from error
        if url.drivername not in {"sqlite", "sqlite+pysqlite"}:
            raise ValueError("This release supports SQLite only.")
        if url.host or url.username or url.password or url.query:
            raise ValueError("Use a plain SQLite file URL or sqlite:///:memory:.")
        if not url.database:
            raise ValueError("Provide a SQLite file path or :memory:.")
        if url.database != ":memory:":
            path = Path(url.database).expanduser()
            if not path.is_absolute():
                path = PROJECT_ROOT / path
            url = url.set(database=path.resolve().as_posix())
        return url.render_as_string(hide_password=False)
