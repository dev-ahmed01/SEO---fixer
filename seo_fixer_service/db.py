"""Persistence boundaries. Postgres in deployment; SQLite is intended for tests only."""
from __future__ import annotations
import os
from sqlalchemy import create_engine
from sqlalchemy.orm import DeclarativeBase, sessionmaker

class Base(DeclarativeBase):
    pass

def make_engine(url: str | None = None):
    uri = url or os.getenv("DATABASE_URL", "sqlite:///./seo-fixer-dev.sqlite3")
    return create_engine(
        uri, pool_pre_ping=True,
        connect_args={"check_same_thread": False} if uri.startswith("sqlite") else {},
    )

engine = make_engine()
SessionLocal = sessionmaker(bind=engine, expire_on_commit=False)

def get_db():
    with SessionLocal() as session:
        yield session

def initialize(engine_override=None):
    from . import models  # noqa: F401 - register schema
    Base.metadata.create_all(bind=engine_override or engine)
