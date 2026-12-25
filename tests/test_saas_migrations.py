"""Validate Alembic on a fresh isolated database."""
from pathlib import Path

import pytest
pytest.importorskip("sqlalchemy")
pytest.importorskip("alembic")

from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, inspect, text


def test_migration_creates_tenant_search_history(tmp_path, monkeypatch):
    root = Path(__file__).resolve().parents[1]
    db = tmp_path / "empty.sqlite3"
    uri = "sqlite:///" + db.as_posix()
    monkeypatch.setenv("DATABASE_URL", uri)
    config = Config(str(root / "alembic.ini"))
    config.set_main_option("script_location", str(root / "migrations"))
    command.upgrade(config, "head")
    engine = create_engine(uri)
    assert "search_metrics" in inspect(engine).get_table_names()
    with engine.connect() as conn:
        assert conn.execute(text("SELECT version_num FROM alembic_version")).scalar_one() == "0002_gsc"
    engine.dispose()
