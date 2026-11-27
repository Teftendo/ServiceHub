"""Configuration priority and paths must behave the same from any directory."""

import pytest
from pydantic import ValidationError
from sqlalchemy.engine import make_url

from backend.core.config import PROJECT_ROOT, Settings


def test_relative_database_path_is_anchored_to_project_root(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    settings = Settings(_env_file=None, database_url="sqlite:///./data/servicehub.db")
    assert (
        make_url(settings.database_url).database == (PROJECT_ROOT / "data/servicehub.db").as_posix()
    )


def test_environment_overrides_dotenv(tmp_path, monkeypatch):
    env_file = tmp_path / ".env"
    env_file.write_text("SERVICEHUB_DATABASE_URL=sqlite:///from-file.db\n", encoding="utf-8")
    monkeypatch.delenv("SERVICEHUB_DATABASE_URL", raising=False)
    assert make_url(Settings(_env_file=env_file).database_url).database.endswith("from-file.db")
    monkeypatch.setenv("SERVICEHUB_DATABASE_URL", "sqlite:///:memory:")
    assert Settings(_env_file=env_file).database_url == "sqlite:///:memory:"


@pytest.mark.parametrize(
    "url",
    ["", "invalid", "postgresql://localhost/servicehub", "sqlite://", "sqlite:///a.db?uri=true"],
)
def test_invalid_or_unsupported_database_urls_are_rejected(url):
    with pytest.raises(ValidationError):
        Settings(_env_file=None, database_url=url)
